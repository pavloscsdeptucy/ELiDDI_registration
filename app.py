import os
import re
import secrets
import sqlite3
import time
from datetime import datetime, timezone

import click
from flask import Flask, g, jsonify, redirect, render_template, request, session, url_for
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf.csrf import CSRFProtect
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.middleware.proxy_fix import ProxyFix

# Settings come from environment variables only (systemd EnvironmentFile in production).
# For local development, a settings file can be named on the command line:
#   python app.py --env-file deploy/eliddi-registration.env.example
# Under gunicorn or the flask command (production) no file is ever read.
if __name__ == "__main__":
    import argparse

    from dotenv import load_dotenv

    _p = argparse.ArgumentParser(description="Registration service (development server)")
    _p.add_argument("--env-file", help="settings file to load (development only)")
    _env_file = _p.parse_known_args()[0].env_file
    if _env_file:
        load_dotenv(_env_file, override=False)

import eliddi_client  # noqa: E402
import mailer  # noqa: E402

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
LINK_MAX_AGE = 30 * 60  # seconds an emailed "manage my details" link is valid
ACCOUNT_SESSION_MAX_AGE = 30 * 60  # seconds the session lasts after the link is opened

app = Flask(__name__, instance_path=os.path.join(BASE_DIR, "instance"))
app.config.update(
    SECRET_KEY=os.environ["SECRET_KEY"],
    DATABASE=os.environ.get("REGISTRATION_DATABASE") or os.path.join(app.instance_path, "registration.db"),
    CONSENT_VERSION=os.environ.get("CONSENT_VERSION", "1.0"),
    SESSION_COOKIE_SECURE=os.environ.get("PUBLIC_BASE_URL", "").startswith("https"),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
)
hops = int(os.environ.get("PROXY_HOPS", 0))
if hops:
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=hops, x_proto=hops, x_host=hops)

CSRFProtect(app)
limiter = Limiter(get_remote_address, app=app, storage_uri="memory://")
signer = URLSafeTimedSerializer(app.config["SECRET_KEY"], salt="account-link")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def db():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"], timeout=10)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA journal_mode=WAL")
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db():
    os.makedirs(os.path.dirname(app.config["DATABASE"]), exist_ok=True)
    conn = sqlite3.connect(app.config["DATABASE"])
    cols = [r[1] for r in conn.execute("PRAGMA table_info(participants)")]
    if cols and "respondent_id" not in cols:  # database from an earlier version
        conn.execute("ALTER TABLE participants ADD COLUMN respondent_id TEXT")
        conn.execute("DROP VIEW IF EXISTS consent_overview")
    with open(os.path.join(BASE_DIR, "schema.sql"), encoding="utf-8") as f:
        conn.executescript(f.read())
    conn.close()


init_db()


@app.cli.command("init-db")
def init_db_command():
    init_db()
    print("Database ready:", app.config["DATABASE"])


@app.after_request
def security_headers(resp):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    return resp


def err(message, status):
    return jsonify(ok=False, message=message), status


def issue_and_email(p, reissue_only=False):
    """Get a login code from the ELiDDI backend and email it.

    The code is shown by the backend only once, so it is emailed immediately and
    never stored. If the email fails, the participant stays 'pending' and can ask
    for a new code (reissue).
    """
    reissued = reissue_only
    if reissue_only:
        res = eliddi_client.reissue(p["reference"])
    else:
        res = eliddi_client.register(p["reference"])
        if not (res.get("status") == "registered" and res.get("code")):
            # "already registered": no code is returned, so replace it
            reissued = True
            res = eliddi_client.reissue(p["reference"])
    # Save the backend's respondentId straight away, before the email is attempted,
    # so a mail failure does not lose it.
    with db():
        db().execute("UPDATE participants SET respondent_id=COALESCE(?, respondent_id), updated_at=? WHERE id=?",
                     (res.get("respondentId"), now(), p["id"]))
    mailer.send_code(p, res["code"], reissued=reissued)
    with db():
        db().execute("UPDATE participants SET status='active', email_sent_at=?, updated_at=? WHERE id=?",
                     (now(), now(), p["id"]))


def participant_by_email(email):
    return db().execute("SELECT * FROM participants WHERE email=?", (email,)).fetchone()


def current_participant():
    """The participant who opened a valid emailed link in the last 30 minutes, or None."""
    ref, ts = session.get("acct_ref"), session.get("acct_ts")
    if not ref or not ts or time.time() - ts > ACCOUNT_SESSION_MAX_AGE:
        return None
    p = db().execute("SELECT * FROM participants WHERE reference=?", (ref,)).fetchone()
    return p if p and p["status"] != "withdrawn" else None


def clean_names_email(d):
    first = (d.get("firstName") or "").strip()
    last = (d.get("surname") or "").strip()
    email = (d.get("email") or "").strip().lower()
    ok = (0 < len(first) <= 100 and 0 < len(last) <= 100
          and len(email) <= 254 and EMAIL_RE.match(email))
    return (first, last, email) if ok else None


# ---------- Pages ----------
@app.get("/")
def welcome():
    return render_template("welcome.html")


@app.get("/consent")
def consent():
    return render_template("consent.html")


@app.get("/account")
def account():
    p = current_participant()
    return render_template("account.html", mode="manage" if p else "request", p=p)


@app.get("/account/manage")
def account_manage():
    """Opened from the emailed link. Starts a 30-minute session, then hides the token from the URL."""
    try:
        reference = signer.loads(request.args.get("token", ""), max_age=LINK_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return render_template("account.html", mode="request", p=None, expired=True), 400
    p = db().execute("SELECT * FROM participants WHERE reference=?", (reference,)).fetchone()
    if not p or p["status"] == "withdrawn":
        return render_template("account.html", mode="request", p=None, expired=True), 400
    session["acct_ref"], session["acct_ts"] = p["reference"], time.time()
    return redirect(url_for("account"))


# ---------- API ----------
@app.post("/api/register")
@limiter.limit("5 per hour")
def api_register():
    d = request.get_json(silent=True) or {}
    parsed = clean_names_email(d)
    if not parsed:
        return err("Please check your name and email address.", 400)
    if d.get("consents") != [True] * 5:
        return err("All consent statements must be confirmed to continue.", 400)
    first, last, email = parsed
    language = (d.get("language") or "en")[:10]

    p = participant_by_email(email)
    if p is None:
        t = now()
        reference = "p-" + secrets.token_hex(6)
        try:
            with db():
                cur = db().execute(
                    "INSERT INTO participants(reference,first_name,last_name,email,created_at,updated_at)"
                    " VALUES (?,?,?,?,?,?)", (reference, first, last, email, t, t))
                db().execute(
                    "INSERT INTO consent_events(participant_id,consent_version,language,consent_given,consented_at)"
                    " VALUES (?,?,?,1,?)", (cur.lastrowid, app.config["CONSENT_VERSION"], language, t))
        except sqlite3.IntegrityError:  # double submit
            pass
        p = participant_by_email(email)

    if p["status"] == "pending":  # new, or an earlier attempt failed half way
        try:
            issue_and_email(p)
        except Exception:
            app.logger.exception("Issuing/emailing code failed for %s", p["reference"])
            return err("Your registration was saved, but we could not send your email. "
                       "Please try again in a few minutes using the account page.", 502)
    # Already active: same answer, so the form does not reveal who is registered.
    return jsonify(ok=True)


@app.post("/api/account/link")
@limiter.limit("5 per hour")
def api_account_link():
    email = ((request.get_json(silent=True) or {}).get("email") or "").strip().lower()
    p = participant_by_email(email) if EMAIL_RE.match(email) else None
    if p and p["status"] != "withdrawn":
        link = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/") + "/account/manage?token=" + signer.dumps(p["reference"])
        try:
            mailer.send_login_link(p["email"], p["first_name"], link)
        except Exception:
            app.logger.exception("Could not send account link")
    return jsonify(ok=True)  # same answer whether or not the email exists


@app.post("/api/account/logout")
def api_account_logout():
    session.pop("acct_ref", None)
    session.pop("acct_ts", None)
    return jsonify(ok=True)


@app.post("/api/account/update")
@limiter.limit("10 per hour")
def api_account_update():
    p = current_participant()
    if not p:
        return err("Your session has expired. Please request a new link.", 401)
    parsed = clean_names_email(request.get_json(silent=True) or {})
    if not parsed:
        return err("Please check your name and email address.", 400)
    first, last, email = parsed
    try:
        with db():
            db().execute("UPDATE participants SET first_name=?, last_name=?, email=?, updated_at=? WHERE id=?",
                         (first, last, email, now(), p["id"]))
    except sqlite3.IntegrityError:
        return err("That email address cannot be used.", 409)
    try:
        mailer.send_details_updated(email, first, last)
        if email != p["email"]:  # tell the previous address too
            mailer.send_email_changed(p["email"], p["first_name"])
    except Exception:
        app.logger.exception("Could not send update confirmation")
    return jsonify(ok=True)


@app.post("/api/account/reissue")
@limiter.limit("3 per hour")
def api_account_reissue():
    p = current_participant()
    if not p:
        return err("Your session has expired. Please request a new link.", 401)
    try:
        issue_and_email(p, reissue_only=(p["status"] == "active"))  # always to the email on file
    except Exception:
        app.logger.exception("Reissue failed for %s", p["reference"])
        return err("We could not issue a new code. Please try again later.", 502)
    return jsonify(ok=True)


@app.cli.command("withdraw")
@click.argument("email")
@click.option("--erase", is_flag=True, help="Also delete all of the participant's data at the backend and here.")
def withdraw_command(email, erase):
    """Withdraw a participant. Default: block login, keep data. --erase: delete everything."""
    p = participant_by_email(email.strip().lower())
    if not p:
        raise click.ClickException("No participant with that email.")
    if erase:
        res = eliddi_client.erase(p["reference"])
        if res.get("status") not in ("erased", "unknown reference"):
            raise click.ClickException("Backend answered: " + str(res))
        with db():
            db().execute("DELETE FROM consent_events WHERE participant_id=?", (p["id"],))
            db().execute("DELETE FROM participants WHERE id=?", (p["id"],))
        click.echo("Erased at the backend and in the registration database.")
    else:
        res = eliddi_client.revoke(p["reference"])
        with db():
            db().execute("UPDATE participants SET status='withdrawn', updated_at=? WHERE id=?", (now(), p["id"]))
        click.echo("Backend: " + str(res.get("status")) + ". Data kept.")


@app.cli.command("progress")
def progress_command():
    """Print each active participant's progress from the backend (for reminders). Prints no names."""
    rows = db().execute("SELECT reference, email FROM participants WHERE status='active'").fetchall()
    emails = {r["reference"]: r["email"] for r in rows}
    for r in eliddi_client.status(list(emails)):
        click.echo("\t".join(str(r.get(k)) for k in
                              ("reference", "status", "questionnaire", "submittedDays", "lastActiveAt", "revoked")))


if __name__ == "__main__":
    app.run(debug=True, port=int(os.environ.get("PORT", 5001)))
