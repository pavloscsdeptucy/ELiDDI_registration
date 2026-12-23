# Installing and running the registration service in production

For the people who will run the study registration service on the same Rocky Linux 10 server as the ELiDDI backend. It assumes you are comfortable with Linux administration, `systemd` and `nginx`, and that the [ELiDDI backend is already installed](https://github.com/CentreforTimeUseResearch/ELiDDI_backend/blob/main/docs/production.md) and running.

If you only want to try it on a laptop, use the local set-up in the [README](../README.md) (`DEV_MODE=1`). **That set-up fakes the ELiDDI API and prints emails in the terminal. It must not be used for a real study** (see [the checklist](#production-checklist)).

## What you are installing

```
Participant's browser ──https──► nginx (443) ──http, this machine only──► gunicorn (127.0.0.1:8001) ──► Flask app ──► SQLite file
                                  │                                                                      │          /var/lib/eliddi/registration.sqlite3
                                  └─ TLS certificate,                                                    ├─► ELiDDI backend (https, server to server): issues login codes
                                     HTTP→HTTPS redirect                                                 └─► SMTP server: emails the code to the participant
```

- **The registration service** (this repository) shows the welcome page, the study information and consent form, and the "manage my details / lost code" page. It stores each participant's name, email and consent record in its own SQLite file, asks the ELiDDI backend to create a login code, and emails that code with the link to the study.
- **Personal details stay here.** The backend only ever receives an opaque `reference` (a pseudonym). Names and emails are never sent to it, so the diary data and the personal details live in two separate databases.
- **The login code is never stored** by this service. The backend shows it once; if a participant loses it, the service asks the backend for a new one.
- **Python 3.12**, which is Rocky 10's own `python3`.

## Before you start

The backend guide has already set up the following. **Do not create them again:** the `eliddi` user, `/var/lib/eliddi`, `/var/backups/eliddi`, nginx with its firewall and SELinux settings, and `python3`, `python3-pip` and `git`. This guide only adds the registration code, its settings, its service, its nginx server block and its backup.

You need:

- The ELiDDI backend running on this server, with `ELIDDI_REGISTRATION_KEY` set in `/etc/eliddi-backend.env` (see "The registration key" in the backend guide).
- A host name for this service (this guide uses `example.org`) with a DNS record pointing at the server, and a TLS certificate and key that cover it. One certificate with several names can serve all the study's sites. A wildcard certificate (`*.example.org`) does **not** cover the bare `example.org`, so the certificate must list `example.org` itself as well.
- The study ID (`mystudy`), the same as in the backend, the diary's `general.experimentID` and the questionnaire's `settings.js`.
- The final address of the study's login page (`STUDY_URL`), which goes into the participant's email.
- An email route approved by your centre's IT (see [Email](#email)).

## 1. Install the packages

```bash
sudo dnf install -y sqlite
```

This is the `sqlite3` command-line tool, used for backups and for looking at the data. `python3`, `python3-pip`, `git` and `nginx` came with the backend.

## 2. Get the code and install its dependencies

The service runs as the same `eliddi` user as the backend, so there is no new user to create. It keeps its database next to the backend's, in `/var/lib/eliddi`, which already exists with the right owner.

```bash
sudo git clone https://github.com/pavloscsdeptucy/ELiDDI_registration /opt/eliddi-registration
cd /opt/eliddi-registration
sudo python3 -m venv venv
sudo venv/bin/pip install -r requirements.txt
sudo chmod +x deploy/eliddi-registration-admin deploy/backup.sh
sudo install -d -o eliddi -g eliddi -m 700 /var/backups/eliddi-registration   # nightly backups
```

`requirements.txt` lists what the server needs to run: Flask, Flask-WTF, Flask-Limiter, python-dotenv, requests and gunicorn. The code stays owned by root; the service only writes in `/var/lib/eliddi`. If the server cannot reach the repository, copy the folder over instead of cloning it; nothing else changes.

## 3. Write the settings file

```bash
cd /opt/eliddi-registration
sudo cp deploy/eliddi-registration.env.example /etc/eliddi-registration.env
sudo chown root:eliddi /etc/eliddi-registration.env
sudo chmod 640 /etc/eliddi-registration.env
sudo nano /etc/eliddi-registration.env
```

**Making `SECRET_KEY`.** Before editing the file, run this on the server, then paste the output after `SECRET_KEY=` in `/etc/eliddi-registration.env`:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

It prints about 43 random characters made of letters, digits, `-` and `_`, so it needs no quoting in the settings file. Make a new one for each installation, never reuse the example value, and never put the real value in the repository.

One `NAME=value` per line: **never put a comment after a value**, because systemd reads it as part of the value and the service refuses to start. Put comments on their own line. A value with special characters (`$`, `\`, quotes, `#`, spaces) must be quoted; systemd's rules differ from a shell's, so prefer random values that avoid those characters. **Keep a copy of `SECRET_KEY` somewhere safe**: without it, links already emailed to participants stop working.

**The registration key comes from the backend.** The service reads two files: `/etc/eliddi-backend.env` first, which already holds `ELIDDI_REGISTRATION_KEY`, then `/etc/eliddi-registration.env`. So the key is set once, in the backend's file, and the two can never disagree. **Do not add an empty `ELIDDI_REGISTRATION_KEY=` line to the registration file** when running in production: the later file wins, and an empty value would replace the real key.

The study ID is not a backend setting, so `EXPERIMENT_ID` goes in the registration file.

The cost of sharing the backend file is that the registration service's process also receives the backend's other secrets (the code hash key, the export password). Both run as `eliddi` and can read that file anyway, but if you prefer to keep them apart, remove the first `EnvironmentFile=` line from the service file and put `ELIDDI_REGISTRATION_KEY=<the same key>` in the registration file instead.

### All the settings

| Setting | Meaning |
| --- | --- |
| `SECRET_KEY` | **Required.** A long random string made with the `python3 -c "import secrets; ..."` command above. It signs sessions and the emailed "manage my details" links. Changing it logs everyone out and invalidates links already emailed. |
| `PUBLIC_BASE_URL` | **Required.** The public address of this service, no trailing slash: `https://example.org`. It is used in email links and images. If it starts with `https`, session cookies are marked secure, so it must be `https` in production. |
| `STUDY_URL` | **Required.** The study's login page, put in the participant's email: `https://study.example.org/`. |
| `CONSENT_VERSION` | Version of the consent text, for example `1.0`. Raise it whenever the consent wording changes, so each consent record says which text was agreed to. |
| `PROXY_HOPS` | **Set to `1`** behind nginx, so the rate limits see each participant's own address. Use `0` only when nothing is in front. |
| `REGISTRATION_DATABASE` | The SQLite file. Use `/var/lib/eliddi/registration.sqlite3`. It must be in a folder the service may write to (`ReadWritePaths` in the service file). Unset, it falls back to `instance/registration.db` inside the app folder, which the service cannot write to. |
| `ELIDDI_API_URL` | The backend's public address, for example `https://diary.example.org`, no trailing slash. |
| `EXPERIMENT_ID` | **Required.** The study ID. It must match the diary's `general.experimentID` and the questionnaire's `settings.js`, or codes will not work. |
| `ELIDDI_REGISTRATION_KEY` | Read from `/etc/eliddi-backend.env` (see above). A wrong key gives `401`; if the backend never loaded its key, the routes answer `404`. |
| `MAIL_FROM` | The sender, for example `"Study name <no-reply@example.org>"`. Keep the quotes: the address contains `<` and `>`. The mail server must allow it as a sender. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS` | The mail server. The service uses STARTTLS, usually on port 587. Leave `SMTP_USER` and `SMTP_PASS` empty if the server accepts this machine by IP address without a login (a relay). |
| `MAIL_CONSOLE` | `1` prints emails (including the login code) in the log instead of sending them. **Must be `0` in production.** |
| `DEV_MODE` | `1` fakes the ELiDDI API and prints emails. **Must be `0` in production.** |

### Email

Microsoft 365 (`smtp.office365.com`) is ending password-based SMTP login, and an account that is not allowed to send gets `535 5.7.139 Authentication unsuccessful`. Agree one of these with your centre's IT before launch:

- An **SMTP relay** that accepts this server's IP address. This is the simplest: leave `SMTP_USER` and `SMTP_PASS` empty.
- A dedicated mailbox with **authenticated SMTP** allowed.
- OAuth2 (the service would need code changes for this).

Test the route with a small script before the launch, and confirm that the email reaches an external address (Gmail, for example) and does not land in spam.

## 4. Start the service and the backup timer

```bash
cd /opt/eliddi-registration
sudo cp deploy/eliddi-registration.service /etc/systemd/system/
sudo cp deploy/eliddi-registration-backup.service deploy/eliddi-registration-backup.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now eliddi-registration eliddi-registration-backup.timer
systemctl status eliddi-registration
curl -I http://127.0.0.1:8001/          # 200 OK
```

The first start creates the database file `/var/lib/eliddi/registration.sqlite3` and its tables by itself, and later starts leave existing data untouched. The same command also enables the nightly backup timer (section 8), as in the backend guide. Nothing needs to be created by hand, and the folder is the one the backend already uses. Never run the app's commands as root (no plain `sudo flask ...`), or the file would be created owned by root and the service could not write to it. Use `sudo -u eliddi`, as below.

`deploy/eliddi-registration-admin` runs the app's commands with the same settings as the service (it reads both settings files), and works from `/var/lib/eliddi` like the backend's `eliddi-admin`. The service runs gunicorn with **one worker** and four threads, bound to `127.0.0.1:8001`. Keep one worker: the rate limits are held in memory, so with several workers each would count separately. If you need more workers, move the limiter to a shared store first.

## 5. Put nginx and HTTPS in front

nginx is already installed and running. Add this server block to `/etc/nginx/conf.d/eliddi.conf` (the file that already serves the backend), or create `/etc/nginx/conf.d/registration.conf`. The existing HTTP-to-HTTPS redirect must also list `example.org`, or port 80 will not redirect for this host name.

```nginx
server {
    listen 443 ssl;
    listen [::]:443 ssl;
    http2 on;
    server_name example.org;

    ssl_certificate     /etc/pki/tls/certs/example.org.crt;
    ssl_certificate_key /etc/pki/tls/private/example.org.key;
    ssl_protocols       TLSv1.2 TLSv1.3;

    client_max_body_size 64k;

    location / {
        proxy_pass http://127.0.0.1:8001;
        proxy_set_header Host $host;
        # SET, not appended to: a client must not be able to choose the address
        # the rate limits see (PROXY_HOPS=1 trusts this one value)
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 30s;
    }
}
```

The Flask app serves its own `/static/` files, so no extra `location` is needed. (`deploy/nginx-registration.conf` has a `/static/` alias to `/opt/...`; if you use it and get `403` on the CSS or images, delete that block or give the folder the right SELinux label.)

```bash
sudo nginx -t
sudo systemctl reload nginx
```

The firewall rules and `httpd_can_network_connect` were already set up for the backend, so nothing more is needed there. Check it from another machine:

```bash
curl -I https://example.org/              # 200
curl -I http://example.org/               # 301 to https
```

## 6. Try the whole chain

1. Open `https://example.org/`, go through the consent page and register with an email address you can read.
2. The email should arrive with the login code and the study link. If the page shows an error, read the log (see [Day to day](#7-day-to-day)).
3. Open the study link, enter the code, add an entry, reload, and check it is still there.
4. Check the participant is in the database (see [Looking at the data](#looking-at-the-data)): `status` is `active` and `respondent_id` is filled in.
5. Remove the test participant so it does not stay in the study:

   ```bash
   sudo -u eliddi /opt/eliddi-registration/deploy/eliddi-registration-admin withdraw you@example.org --erase
   ```

## 7. Day to day

|                      |                                                                                                |
| -------------------- | ---------------------------------------------------------------------------------------------- |
| Is it running?       | `systemctl status eliddi-registration`                                                                |
| Application log      | `journalctl -u eliddi-registration` (add `-f` to follow, `--since today` to narrow)                   |
| nginx logs           | `/var/log/nginx/access.log` and `error.log`                                                    |
| Restart              | `sudo systemctl restart eliddi-registration` (picks up changes to `/etc/eliddi-registration.env`)    |
| Backup log           | `journalctl -u eliddi-registration-backup`; next run: `systemctl list-timers eliddi-registration-backup.timer`                  |

The log shows failures to issue or email a code, with the participant's `reference` but not their code.

### Looking at the data

```bash
sudo -u eliddi sqlite3 -header -column /var/lib/eliddi/registration.sqlite3 \
  "SELECT reference, respondent_id, status, email_sent_at FROM participants;"
```

- `participants`: one row per person (name, email, `reference`, the backend's `respondent_id`, `status`: `pending`, `active` or `withdrawn`).
- `consent_events`: one row for every consent decision, with the text version, language and the server's UTC time.
- `consent_overview`: a view with each participant's latest consent decision.

A participant with `status = pending` and an empty `respondent_id` is one whose code was not issued or not emailed. Registering again with the same email, or choosing "lost code" on the account page, issues a new code and fixes it.

### Exporting consents

```bash
sudo -u eliddi sqlite3 -header -csv /var/lib/eliddi/registration.sqlite3 \
  "SELECT * FROM consent_overview;" > consents.csv
```

The file holds names and emails: keep it on an encrypted disk, and delete it when you no longer need it.

### Following progress

```bash
sudo -u eliddi /opt/eliddi-registration/deploy/eliddi-registration-admin progress
```

This lists each active participant's progress as reported by the backend. Deciding who has finished (how many diary days count) is up to the study; sending reminder emails is not built yet.

### Withdrawals

```bash
sudo -u eliddi /opt/eliddi-registration/deploy/eliddi-registration-admin withdraw someone@example.org           # revoke: login blocked, data kept
sudo -u eliddi /opt/eliddi-registration/deploy/eliddi-registration-admin withdraw someone@example.org --erase   # erase here and at the backend; cannot be undone
```

## 8. Backups and restore

This database holds participants' names, emails and consent records. Back it up, and protect the backups like the database itself. The backend's own backup (`eliddi-backup.timer`, into `/var/backups/eliddi`) covers only the diary database, so this service has its own timer and its own folder, so that the backend's clean-up of old backups never touches these.

The script `deploy/backup.sh` makes a consistent copy of the database with `sqlite3 .backup` (safe while the service is running) into `/var/backups/eliddi-registration/<timestamp>/`. It checks the copy with `PRAGMA integrity_check`, keeps backups for 30 days (`KEEP_DAYS`) and deletes only older folders it made itself. Run one by hand with `sudo -u eliddi /opt/eliddi-registration/deploy/backup.sh`.

The timer was installed and enabled in section 4. The service (`deploy/eliddi-registration-backup.service`) runs the script as `eliddi` and reads `/etc/eliddi-registration.env`, so it backs up the file named in `REGISTRATION_DATABASE`. The timer (`deploy/eliddi-registration-backup.timer`) starts it every night at 02:45, 15 minutes after the backend's. To check, run one backup by hand:

```bash
sudo systemctl start eliddi-registration-backup        # run one now
ls /var/backups/eliddi-registration/
```

**Copy `/var/backups/eliddi-registration` off the server**, next to `/var/backups/eliddi`, with your centre's usual backup. A backup on the same disk does not survive the disk.

**Restore:**

```bash
sudo systemctl stop eliddi-registration
sudo cp /var/lib/eliddi/registration.sqlite3 /var/lib/eliddi/registration.sqlite3.before-restore
sudo cp /var/backups/eliddi-registration/<timestamp>/registration.sqlite3 /var/lib/eliddi/registration.sqlite3
sudo chown eliddi:eliddi /var/lib/eliddi/registration.sqlite3
sudo rm -f /var/lib/eliddi/registration.sqlite3-wal /var/lib/eliddi/registration.sqlite3-shm
sudo systemctl start eliddi-registration
```

Restoring loses anyone who registered after the backup was taken, but the backend still has their login codes. Compare the two lists (`eliddi-registration-admin progress` against the backend's respondents) before inviting them to register again.

Keep a copy of `SECRET_KEY` and of `/etc/eliddi-registration.env` with your records (in a password manager, not in the repository). Without the same `SECRET_KEY`, links already emailed stop working.

## 9. Upgrading

```bash
sudo -u eliddi /opt/eliddi-registration/deploy/backup.sh
cd /opt/eliddi-registration
sudo git pull                                   # or: git checkout <version>
sudo venv/bin/pip install -r requirements.txt
sudo systemctl restart eliddi-registration
journalctl -u eliddi-registration -n 30         # a clean start, no errors
```

The database is checked at every start. Existing tables are left as they are, so a change to `schema.sql` that alters an existing table needs a manual migration: read the release notes first.

## Production checklist

Before the first real participant registers, check each of these:

- [ ] `DEV_MODE=0` and `MAIL_CONSOLE=0`.
- [ ] `SECRET_KEY` is long and random, and is in your records.
- [ ] `PUBLIC_BASE_URL` starts with `https://` and is the real public address, so email links and images work.
- [ ] `STUDY_URL` is the final study login address.
- [ ] `EXPERIMENT_ID` matches the backend, the diary and the questionnaire.
- [ ] `ELIDDI_REGISTRATION_KEY` is set in `/etc/eliddi-backend.env` (16+ random characters), is not repeated or emptied in `/etc/eliddi-registration.env`, and is not in the repository.
- [ ] `PROXY_HOPS=1` and nginx **sets** `X-Forwarded-For` as above.
- [ ] Served over HTTPS only; port 8001 is not reachable from outside (`ss -ltn` shows it on `127.0.0.1`).
- [ ] The email route is approved by your centre's IT, a test email reaches an external inbox, and `MAIL_FROM` is allowed.
- [ ] The consent text, `CONSENT_VERSION` and the data-protection statement are approved by the research ethics process.
- [ ] `/etc/eliddi-registration.env` is `chmod 640`, owned by `root:eliddi` (the admin command runs as `eliddi` and must be able to read `/etc/eliddi-backend.env` too), and `/var/lib/eliddi/registration.sqlite3` is owned by `eliddi`.
- [ ] The nightly backup runs, and `/var/backups/eliddi-registration` is copied off the server.
- [ ] `journalctl -u eliddi-registration` shows no errors at start-up.
- [ ] You registered a test participant, received the email, logged in with the code, and then erased the test participant.

## What is not decided or built yet

- **The email route.** Your centre's mail transport and its credentials or relay are not yet agreed. The service sends with STARTTLS and, optionally, a username and password.
- **Reminder emails.** `flask --app app progress` shows who has not finished, but nothing sends reminders yet.
- **Third-party assets.** Bootstrap is loaded from the jsDelivr CDN, so participants' browsers contact a third party. Self-host it if that is not acceptable.
- **Data retention and deletion** are the study's and your centre's decisions. A participant can be found by email or `reference`, and `withdraw --erase` removes them here and at the backend.
- **More than one worker.** The rate limits are in memory, so the service must run with one worker unless the limiter is moved to a shared store.

## If something is wrong

| You see | Likely cause |
| --- | --- |
| `502 Bad Gateway` from nginx | The service is down (`systemctl status eliddi-registration`) or SELinux blocks nginx (`sudo ausearch -m avc -ts recent`; `httpd_can_network_connect` must be on). |
| The service exits at start; the log says `KeyError: 'SECRET_KEY'` or a setting is missing | A required value is missing from `/etc/eliddi-registration.env`, or the file is unreadable. Check `EnvironmentFile` in the unit and the file's permissions (`root:eliddi`, `640`). |
| The service refuses to start with a strange value | A comment sits after a value in the settings file. Put comments on their own line. |
| The log says `Issuing/emailing code failed` and the cause is `SMTPAuthenticationError (535 5.7.139)` | Microsoft rejected the SMTP login: the account is not allowed to use authenticated SMTP, or password login is blocked. Ask your centre's IT for a relay or an allowed mailbox. |
| The participant has `status = pending` and an empty `respondent_id` | The backend call or the email failed. Read the log. Registering again with the same email issues a new code. |
| The backend answers `404` to `/registration/...` | `ELIDDI_REGISTRATION_KEY` is not set or did not load in the backend. Set it in `/etc/eliddi-backend.env` and restart `eliddi-backend`. |
| The backend answers `401` | The key this service sends is not the backend's: check for an `ELIDDI_REGISTRATION_KEY=` line in `/etc/eliddi-registration.env` that overrides it. |
| The backend answers `429` | Too many wrong keys or failed attempts from this address. Wait for the window to pass (15 minutes by default). |
| The service cannot reach the backend (connection error) | `ELIDDI_API_URL` is wrong, the backend is down, or the certificate does not cover the host name. Test with `curl -i $ELIDDI_API_URL/`. |
| The login code is rejected with "invalid code" | `EXPERIMENT_ID` differs between the services, or the backend's `ELIDDI_CODE_HASH_KEY` changed. |
| Email links point to the wrong address or `http://` | `PUBLIC_BASE_URL` is wrong. Fix it and restart. |
| Sessions or forms fail only on `http://` | `PUBLIC_BASE_URL` starts with `https`, so cookies are marked secure and are not sent over plain HTTP. Use HTTPS. |
| Every participant gets `429` after a few mistakes together | `PROXY_HOPS` is `0` behind nginx, so everyone shares the proxy's address. Set it to `1`. |
| Rate limits seem to reset by themselves | The service runs with more than one worker. Use `--workers 1`. |
| `database is locked` in the log | Something else has the file open for writing (a stray editor or a long query). Close it. |
| Participants' emails go to spam | The sending domain's SPF/DKIM settings do not cover the sender. Ask your centre's IT. |
| `No module named app` when running the admin command | The command was not run through `deploy/eliddi-registration-admin`, which sets `PYTHONPATH`. |
| `attempt to write a readonly database` or `unable to open database file` | `REGISTRATION_DATABASE` is not set, or points outside `/var/lib/eliddi` (the only writable path in the service file), or the folder is not owned by `eliddi`. |
