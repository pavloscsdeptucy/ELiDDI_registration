import os
import smtplib
from email.message import EmailMessage
from flask import render_template


def _send(to, subject, template, **ctx):
    ctx.setdefault("base_url", os.environ.get("PUBLIC_BASE_URL", "http://localhost:5000").rstrip("/"))
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = os.environ.get("MAIL_FROM", "YOUR-PROJECT-NAME <no-reply@example.org>")
    msg["To"] = to
    msg.set_content(render_template(f"email/{template}.txt", **ctx))
    msg.add_alternative(render_template(f"email/{template}.html", **ctx), subtype="html")

    if os.environ.get("DEV_MODE") == "1" or os.environ.get("MAIL_CONSOLE") == "1":
        print(f"\n--- EMAIL to {to}: {subject} ---\n{msg.get_body(('plain',)).get_content()}\n---")
        return
    with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT", 587)), timeout=20) as s:
        s.starttls()
        if os.environ.get("SMTP_USER"):  # leave SMTP_USER empty for an IP-based relay without login
            s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"])
        s.send_message(msg)


def send_code(p, code, reissued=False):
    subject = "Your new MUMTIME login code" if reissued else "Welcome to MUMTIME: your login code"
    _send(p["email"], subject, "participant_code", first_name=p["first_name"], last_name=p["last_name"],
          code=code, reissued=reissued, study_url=os.environ["STUDY_URL"])


def send_login_link(email, first_name, link):
    _send(email, "MUMTIME: manage your details", "account_link", first_name=first_name, link=link)


def send_email_changed(old_email, first_name):
    _send(old_email, "MUMTIME: your email address was changed", "email_changed", first_name=first_name)


def send_details_updated(email, first_name, last_name):
    _send(email, "MUMTIME: your details were updated", "details_updated",
          first_name=first_name, last_name=last_name)
