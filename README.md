# Rex — Personal Life OS (WhatsApp)

A WhatsApp bot that runs your life: tasks & reminders with status tracking,
people & birthdays, goals & milestones, habits & streaks, notes, and an
automated weekly review. You talk to it like a friend; it pings you back.

No app, no browser — the interface **is** WhatsApp.

---

## Stack

| Layer        | Tech                          |
|--------------|-------------------------------|
| Language     | Python 3.14                   |
| Web          | FastAPI + Uvicorn             |
| Database     | MySQL                         |
| Scheduler    | APScheduler                   |
| WhatsApp     | Twilio WhatsApp API           |
| NLP (now)    | Regex parser (`parser.py`)    |
| NLP (future) | Claude API (drop-in swap)     |

---

## Files

| File               | Responsibility                                        |
|--------------------|-------------------------------------------------------|
| `main.py`          | FastAPI app, `/webhook`, routes every intent          |
| `parser.py`        | Turns a WhatsApp message into an intent (`action`)    |
| `database.py`      | All MySQL reads/writes + `init_db()`                  |
| `scheduler.py`     | Background jobs: reminders, habit check-ins, events, weekly review |
| `twilio_client.py` | Sends WhatsApp messages                               |
| `setup.sql`        | One-shot schema (also auto-created by `init_db()`)    |
| `.env`             | Secrets & config (never committed)                    |

---

## Run locally (current setup)

1. **MySQL** — make sure it's running (XAMPP), then load the schema once.
   `init_db()` also creates tables on startup, so this is optional.
2. **Config** — copy `.env.example` to `.env` and fill in Twilio creds,
   your number, MySQL password, and `TIMEZONE`.
3. **Install deps**
   ```
   pip install -r requirements.txt
   ```
4. **Start the server**
   ```
   python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload
   ```
5. **Expose it for Twilio** (local testing only — needs a public URL)
   ```
   ngrok http 8000
   ```
   Put the `https://…ngrok…/webhook` URL into the Twilio WhatsApp sandbox
   under **"When a message comes in"** (HTTP POST).

---

## Deploy to Ubuntu (24/7, no laptop, no ngrok)

Once your network guy gives you a public IP / domain:

1. **Copy the code & install**
   ```
   git clone <your-repo> /opt/rex && cd /opt/rex
   python3 -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   ```
2. **MySQL** — install, create the DB, load `setup.sql`.
3. **`.env`** — same values as local, but real MySQL creds and
   `TIMEZONE=Africa/Dar_es_Salaam`.
4. **Set the server clock to your timezone** (important — see note below):
   ```
   sudo timedatectl set-timezone Africa/Dar_es_Salaam
   ```
5. **Run it as a service** so it restarts on reboot/crash. Create
   `/etc/systemd/system/rex.service`:
   ```ini
   [Unit]
   Description=Rex Personal Life OS
   After=network.target mysql.service

   [Service]
   WorkingDirectory=/opt/rex
   ExecStart=/opt/rex/.venv/bin/uvicorn main:app --host 0.0.0.0 --port 8000
   Restart=always
   EnvironmentFile=/opt/rex/.env

   [Install]
   WantedBy=multi-user.target
   ```
   ```
   sudo systemctl enable --now rex
   ```
6. **HTTPS** — Twilio requires a public HTTPS webhook. Put Nginx in front
   with a free Let's Encrypt cert (Certbot), proxying to `localhost:8000`.
   Then set the Twilio webhook to `https://yourdomain/webhook`.
7. **Go live on real WhatsApp** — the Twilio sandbox is for testing. For a
   permanent number, apply for the Twilio WhatsApp Business sender.

---

## Swapping in Claude API (the "brain" upgrade)

Today `parser.py` understands structured phrasing. To make Rex understand
*anything* in natural language, replace one function — `parse_message()` —
with a call to Claude that returns the same `{"action": ..., ...}` dict the
rest of the app already expects. Nothing else has to change.

- Keep the regex parser as a fast/offline fallback when the API is
  unreachable or rate-limited.
- The `unknown` action is the natural hand-off point: if regex can't match,
  ask Claude.

---

## Timezone note (read this before deploying)

All times are stored and compared as **naive** datetimes. The app's Python
clock (`datetime.now()`) and MySQL's `NOW()` must agree, which they do as
long as **the server's OS timezone is set to your timezone** (step 4 above).
`TIMEZONE` in `.env` is used by the date parser for phrases like "3pm".
Keep both in sync.

---

## Command cheat sheet

**Tasks** — `Remind me at 3pm to call John` · `List` · `Delete #3` ·
`History <task>` · reply `done` / `partial` / `snooze 2h` / `skip`

**People** — `Add Sarah as my friend` · `Sarah's birthday is June 3` ·
`Note about Sarah: …` · `Tell me about Sarah` · `I spoke to John today` ·
`People`

**Goals** — `Goal: move out by December 2026` ·
`Milestone: save $500 for move out goal` · `Goals` · `I completed <goal>`

**Habits** — `Habit: read 20 minutes every day at 9pm` · `Habits` ·
reply `yes` / `no` / `skip` at check-in

**Notes** — `Note: server password is in Notion` · `What do I know about server`

**Review** — `Weekly review` (also auto-sent Sundays 8pm)
