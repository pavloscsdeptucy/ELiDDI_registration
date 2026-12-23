# ELiDDI registration service

A small Flask + SQLite app that signs participants up for an ELiDDI study: a welcome page, the study information and consent form, registration, and a "manage my details / lost code" page. It calls the ELiDDI backend's registration API server to server to issue login codes, and emails each code to the participant with the link to the study.

Personal details (name, email, consent) are kept here, in their own database. The backend only receives an opaque `reference`, so diary data and personal details stay apart.

## Run locally (no backend, no SMTP)

```bash
python3 -m venv venv && source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp deploy/eliddi-registration.env.example local.env     # never commit local.env
```

Edit `local.env` for local use:

```
SECRET_KEY=any-long-random-string
PUBLIC_BASE_URL=http://localhost:5001
PROXY_HOPS=0
DEV_MODE=1
REGISTRATION_DATABASE=instance/registration.db
```

Then:

```bash
flask --app app init-db     # needs the settings in the environment, see below
python app.py --env-file local.env     # http://localhost:5001
```

With `DEV_MODE=1` the ELiDDI API is faked and emails are printed in the terminal. The settings file is read **only** when you start the app with `python app.py --env-file <path>`. Under gunicorn or the `flask` command no file is read: the settings must already be in the environment (on a server, systemd supplies them). To run a `flask` command locally, load the file into your shell first, for example `set -a; . ./local.env; set +a` (bash) or set the variables by hand in PowerShell.

To use the real ELiDDI backend from your machine instead of the fake one, set `DEV_MODE=0`, `ELIDDI_API_URL`, `ELIDDI_REGISTRATION_KEY` and `EXPERIMENT_ID`. Set `MAIL_CONSOLE=1` to keep printing emails (they contain the login code) instead of sending them.

## Configuration

The settings are environment variables. In production they come from `/etc/eliddi-registration.env` (a copy of `deploy/eliddi-registration.env.example`) and, for `ELIDDI_REGISTRATION_KEY`, from `/etc/eliddi-backend.env`. Keep comments on their own lines, never after a value: systemd does not strip them. Never commit a real settings file.

### Always required

| Variable | What to put |
|---|---|
| `SECRET_KEY` | A long random string: `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`. It signs sessions and the emailed account links. Changing it later invalidates open sessions and links already emailed. |
| `PUBLIC_BASE_URL` | Public address of this app, no trailing slash, for example `https://example.org`. Used in email links and images. `https` in production. Locally: `http://localhost:5001`. |
| `STUDY_URL` | The study's login page, put in the participant's email. |
| `EXPERIMENT_ID` | The study ID. Must match the diary's `general.experimentID`, the questionnaire's `settings.js` and the study the respondents are registered for. |
| `CONSENT_VERSION` | Version of the consent text, for example `1.0`. Raise it whenever the wording changes. |

### Storage and proxy

| Variable | What to put |
|---|---|
| `REGISTRATION_DATABASE` | Path of the SQLite file, for example `/var/lib/eliddi/registration.sqlite3`. Unset, it falls back to `instance/registration.db` in the app folder. |
| `PROXY_HOPS` | `1` behind nginx, `0` when running locally. |

### ELiDDI backend connection

| Variable | What to put |
|---|---|
| `ELIDDI_API_URL` | The backend's address, for example `https://diary.example.org`, no trailing slash. Locally: `http://localhost:5000`. |
| `ELIDDI_REGISTRATION_KEY` | The same value as `ELIDDI_REGISTRATION_KEY` in the backend. In production it is read from `/etc/eliddi-backend.env`: do not repeat it, or leave it empty, in the registration settings file. |

### Email

| Variable | What to put |
|---|---|
| `MAIL_FROM` | Sender, in quotes in a settings file, for example `"Study name <no-reply@example.org>"`. It must be an address the SMTP server allows. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS` | Mail server details. The app uses STARTTLS, usually port 587. Leave `SMTP_USER` and `SMTP_PASS` empty if the server accepts this machine by IP address without a login (a relay). Microsoft 365 (`smtp.office365.com`) is ending password-based SMTP login: agree the method with your IT first. |
| `MAIL_CONSOLE` | `1` prints emails (including the login code) in the log instead of sending them, while still calling the real backend. Testing only. |

### Development only

- `DEV_MODE`: `1` fakes the ELiDDI API and prints emails. Must be `0` in production.
- `PORT`: the port of `python app.py` (default `5001`).

## Pages and API

| Route | Purpose |
|---|---|
| `/` | Welcome page |
| `/consent` | Information, consent and registration |
| `/account` | Enter the registered email; a secure link is emailed (valid 30 min) |
| `/account/manage?token=...` | Opens from the email link, starts a 30-minute session, redirects to `/account` where details can be edited and a new code requested |
| `POST /api/register` | Creates participant + consent record, issues and emails the code |
| `POST /api/account/link`, `/logout`, `/update`, `/reissue` | Account actions |

## Data

The SQLite database (WAL mode) has the tables `participants` and `consent_events`, and the view `consent_overview` (one row per participant: reference, name, email, consent, version, language, UTC time).

```bash
sqlite3 -header -csv "$REGISTRATION_DATABASE" "SELECT * FROM consent_overview;" > consents.csv
```

The file holds names and emails: keep it protected and delete it when it is no longer needed.

The login code is never stored. The backend shows it once; if a participant loses it, they use "lost code" on the account page, which asks the backend for a new one. A participant whose email failed (`status = pending`, empty `respondent_id`) is fixed the same way, or by registering again with the same email.

Back up with `sqlite3 "$REGISTRATION_DATABASE" ".backup /path/to/backup.sqlite3"`. The production guide sets up a nightly timer.

## Commands

On a server, run these through the wrapper, which loads the same settings as the service:

```bash
sudo -u eliddi deploy/eliddi-registration-admin init-db                              # create the database (safe to repeat)
sudo -u eliddi deploy/eliddi-registration-admin withdraw someone@example.org          # revoke: login blocked, data kept
sudo -u eliddi deploy/eliddi-registration-admin withdraw someone@example.org --erase  # erase here and at the backend (cannot be undone)
sudo -u eliddi deploy/eliddi-registration-admin progress                              # each active participant's status at the backend
```

Locally, the same commands are `flask --app app init-db`, `flask --app app withdraw ...` and `flask --app app progress`, with the settings in the environment.

## Production

See [docs/production.md](docs/production.md) for the full guide: installing on Rocky Linux 10 behind nginx, the systemd service, backups, upgrades, a checklist and troubleshooting. The files it uses are in `deploy/`:

| File | What |
|---|---|
| `deploy/eliddi-registration.env.example` | Template for `/etc/eliddi-registration.env`. |
| `deploy/eliddi-registration.service` | systemd unit: gunicorn on `127.0.0.1:8001`, running as the `eliddi` user. |
| `deploy/eliddi-registration-admin` | Runs `init-db`, `withdraw` and `progress` with the service's settings. |
| `deploy/nginx-registration.conf` | Example nginx server block. |

Keep `--workers 1`: the rate limits are in memory, so more workers would each count separately. Use a shared store for the limiter before raising it.

## Before going live

- Set `STUDY_URL` to the final study login address.
- Agree the email route with your IT and test that a message reaches an external inbox.
- Reminders: `progress` lists each active participant's backend status. Deciding who is "finished" (how many diary days) is up to the study; sending reminder emails is not built yet.
- Bootstrap is loaded from the jsDelivr CDN. Self-host it if you do not want participants' browsers to contact a third party.
- Check the consent text and `CONSENT_VERSION` with whoever approves the study.

## Account page: security note

`/account` sends a link (valid 30 minutes) to the registered address, so only the owner of the inbox can change details or request a new code. The same reply is shown whether or not the email is registered. Changing the email address also notifies the previous address. Limits per IP: 5 links/hour, 10 updates/hour, 3 new codes/hour.
