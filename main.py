from contextlib import asynccontextmanager
from fastapi import FastAPI, Form
from fastapi.responses import PlainTextResponse
from twilio.twiml.messaging_response import MessagingResponse

from database import init_db, add_reminder, get_upcoming, delete_reminder
from scheduler import start_scheduler, stop_scheduler
from parser import parse_message


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    start_scheduler()
    yield
    stop_scheduler()


app = FastAPI(lifespan=lifespan)


def _twiml(message: str) -> PlainTextResponse:
    resp = MessagingResponse()
    resp.message(message)
    return PlainTextResponse(str(resp), media_type="application/xml")


@app.post("/webhook")
async def webhook(Body: str = Form(...), From: str = Form(...)):
    phone = From.replace("whatsapp:", "")
    result = parse_message(Body)

    if result["action"] == "add":
        rid = add_reminder(result["task"], result["remind_at"], result["repeat_type"], phone)
        time_str = result["remind_at"].strftime("%A, %d %b %Y at %I:%M %p")
        repeat_note = f" (repeats {result['repeat_type']})" if result["repeat_type"] != "none" else ""
        return _twiml(
            f"✅ Got it! I'll remind you *{time_str}*{repeat_note}:\n\n"
            f"_{result['task']}_\n\nReminder ID: #{rid}"
        )

    if result["action"] == "list":
        reminders = get_upcoming(phone)
        if not reminders:
            return _twiml("\U0001f4ed You have no upcoming reminders.")
        lines = ["\U0001f4cb *Your upcoming reminders:*\n"]
        for r in reminders:
            t = r["remind_at"].strftime("%d %b at %I:%M %p")
            repeat = f" \U0001f501 {r['repeat_type']}" if r["repeat_type"] != "none" else ""
            lines.append(f"#{r['id']} — {r['task']}\n   ⏰ {t}{repeat}")
        return _twiml("\n\n".join(lines))

    if result["action"] == "delete":
        ok = delete_reminder(result["id"], phone)
        msg = f"\U0001f5d1️ Reminder #{result['id']} deleted." if ok else f"❌ Couldn't find reminder #{result['id']}."
        return _twiml(msg)

    if result["action"] == "help":
        return _twiml(
            "\U0001f916 *Reminder Bot — Commands:*\n\n"
            "• *Remind me at 3pm to call John*\n"
            "• *Remind me tomorrow at 9am to review PR*\n"
            "• *Remind me every day at 8am to check tasks*\n"
            "• *Remind me in 2 hours to push the build*\n"
            "• *Remind me next Monday at 10am to send invoice*\n\n"
            "• *List* — show upcoming reminders\n"
            "• *Delete #3* — delete reminder 3\n"
            "• *Help* — show this message"
        )

    if result["action"] == "error":
        return _twiml(f"❓ {result['message']}")

    return _twiml("❓ I didn't understand that. Type *Help* to see what I can do.")


@app.get("/health")
def health():
    return {"status": "running"}
