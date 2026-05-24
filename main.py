from contextlib import asynccontextmanager
from datetime import datetime, timedelta
import re

from fastapi import FastAPI, Form
from fastapi.responses import PlainTextResponse
from twilio.twiml.messaging_response import MessagingResponse

from database import (
    init_db,
    get_or_create_user,
    add_task,
    get_task,
    get_upcoming_tasks,
    delete_task,
    update_task_status,
    reschedule_task,
    complete_recurring_task,
    log_task_history,
    get_task_history,
    find_task_by_title,
    get_pending_reply,
    clear_pending_reply,
    set_pending_reply,
)
from scheduler import start_scheduler, stop_scheduler
from parser import parse_message, parse_snooze


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    start_scheduler()
    yield
    stop_scheduler()


app = FastAPI(lifespan=lifespan)


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _twiml(message: str) -> PlainTextResponse:
    resp = MessagingResponse()
    resp.message(message)
    return PlainTextResponse(str(resp), media_type="application/xml")


def _fmt_time(dt: datetime) -> str:
    return dt.strftime("%a %d %b %Y at %I:%M %p")


def _fmt_short(dt: datetime) -> str:
    return dt.strftime("%d %b at %I:%M %p")


# ─── Task Status Reply Handler ────────────────────────────────────────────────

def _handle_task_status(body: str, pending: dict, user: dict) -> PlainTextResponse:
    reply = body.strip().lower()
    task = get_task(pending["context_id"])

    if not task:
        clear_pending_reply(user["phone"])
        return _twiml("That reminder no longer exists. Send *List* to see what's active.")

    title = task["title"]
    snooze_count = task["snooze_count"]

    # ── Done ──
    if reply in {"done", "✅", "completed", "finish", "finished", "yes"}:
        if task["repeat_type"] != "none":
            complete_recurring_task(task["id"], task["repeat_type"], task["remind_at"])
        else:
            update_task_status(task["id"], "done")
        log_task_history(task["id"], "done")
        clear_pending_reply(user["phone"])
        if snooze_count >= 3:
            return _twiml(f"✅ Finally! After {snooze_count} snooze(s), you did it. Proud of you. 🎉\n\n_{title}_")
        return _twiml(f"✅ Done! Great work.\n\n_{title}_")

    # ── Partial ──
    if reply in {"partial", "⚡", "partly", "halfway", "started", "in progress"}:
        log_task_history(task["id"], "partial", note="User reported partial progress")
        clear_pending_reply(user["phone"])
        return _twiml(f"⚡ Noted — partial progress. I'll remind you again at the same time.\n\n_{title}_")

    # ── Skip ──
    if reply in {"skip", "🚫", "cancel", "drop", "ignore", "no"}:
        update_task_status(task["id"], "skipped")
        log_task_history(task["id"], "skipped")
        clear_pending_reply(user["phone"])
        return _twiml(f"🚫 Skipped and removed.\n\n_{title}_")

    # ── Snooze ──
    if any(kw in reply for kw in ["snooze", "later", "tomorrow", "remind", "hour", "min"]):
        new_dt = parse_snooze(reply)
        if new_dt:
            reschedule_task(task["id"], new_dt, increment_snooze=True)
            log_task_history(task["id"], "snoozed", snoozed_until=new_dt)
            clear_pending_reply(user["phone"])
            new_count = snooze_count + 1
            note = f"\n\n_({new_count} snooze{'s' if new_count > 1 else ''}  total on this one)_" if new_count >= 2 else ""
            return _twiml(f"⏰ Snoozed. I'll remind you *{_fmt_short(new_dt)}*.\n\n_{title}_{note}")
        return _twiml(
            "When should I remind you?\n"
            "Try: *snooze 2h* · *snooze 30m* · *snooze tomorrow* · *snooze Monday*"
        )

    # ── Unrecognised ──
    return _twiml(
        "Reply with one of:\n"
        "*done* ✅ — completed\n"
        "*partial* ⚡ — did some of it\n"
        "*snooze 2h* ⏰ — remind me in 2 hours\n"
        "*snooze tomorrow* ⏰ — remind me tomorrow morning\n"
        "*skip* 🚫 — drop it"
    )


# ─── Webhook ──────────────────────────────────────────────────────────────────

@app.post("/webhook")
async def webhook(Body: str = Form(...), From: str = Form(...)):
    phone = From.replace("whatsapp:", "")
    user = get_or_create_user(phone)

    # ── Check if Rex is waiting for a reply ──
    pending = get_pending_reply(phone)
    if pending:
        if pending["context_type"] == "task_status":
            return _handle_task_status(Body, pending, user)

    # ── Parse as a new command ──
    result = parse_message(Body)

    # ── Add reminder/task ──
    if result["action"] == "add":
        task_id = add_task(
            user_id=user["id"],
            title=result["task"],
            remind_at=result["remind_at"],
            repeat_type=result["repeat_type"],
        )
        repeat_note = f" _(repeats {result['repeat_type']})_" if result["repeat_type"] != "none" else ""
        return _twiml(
            f"✅ Got it! I'll remind you *{_fmt_time(result['remind_at'])}*{repeat_note}:\n\n"
            f"_{result['task']}_\n\nReminder ID: #{task_id}"
        )

    # ── List upcoming reminders ──
    if result["action"] == "list":
        tasks = get_upcoming_tasks(user["id"])
        if not tasks:
            return _twiml("📭 You have no upcoming reminders.")
        lines = ["📋 *Upcoming reminders:*\n"]
        for t in tasks:
            snooze = f" _(snoozed {t['snooze_count']}×)_" if t["snooze_count"] > 0 else ""
            repeat = f" 🔁 {t['repeat_type']}" if t["repeat_type"] != "none" else ""
            lines.append(f"#{t['id']} — {t['title']}\n   ⏰ {_fmt_short(t['remind_at'])}{repeat}{snooze}")
        return _twiml("\n\n".join(lines))

    # ── Task history ──
    if result["action"] == "history":
        search = result.get("search", "")
        matches = find_task_by_title(user["id"], search)
        if not matches:
            return _twiml(f"Couldn't find a task matching *{search}*.")
        task = matches[0]
        history = get_task_history(task["id"])
        lines = [f"📋 *History: {task['title']}*\n"]
        icons = {
            "created": "🆕", "fired": "🔔", "done": "✅",
            "partial": "⚡", "snoozed": "⏰", "skipped": "🚫",
            "cancelled": "❌", "edited": "✏️",
        }
        for h in history:
            icon = icons.get(h["event_type"], "•")
            when = h["created_at"].strftime("%d %b %Y %I:%M %p")
            note = f" — {h['note']}" if h.get("note") else ""
            lines.append(f"{icon} {h['event_type'].capitalize()} on {when}{note}")
        return _twiml("\n".join(lines))

    # ── Delete ──
    if result["action"] == "delete":
        ok = delete_task(result["id"], user["id"])
        msg = f"🗑️ Reminder #{result['id']} deleted." if ok else f"❌ Couldn't find reminder #{result['id']}."
        return _twiml(msg)

    # ── Help ──
    if result["action"] == "help":
        return _twiml(
            "🤖 *Rex — Your Personal Life OS*\n\n"
            "*Tasks & Reminders*\n"
            "• Remind me at 3pm to call John\n"
            "• Remind me tomorrow at 9am to review PR\n"
            "• Remind me every day at 8am to check tasks\n"
            "• Remind me in 2 hours to push the build\n"
            "• Remind me next Monday at 10am to send invoice\n\n"
            "*Managing Reminders*\n"
            "• *List* — upcoming reminders\n"
            "• *Delete #3* — remove reminder 3\n"
            "• *History [task name]* — full timeline of a task\n\n"
            "More features coming: goals, habits, people, notes.\n"
            "• *Help* — show this message"
        )

    # ── Error from parser ──
    if result["action"] == "error":
        return _twiml(f"❓ {result['message']}")

    return _twiml("❓ I didn't understand that. Type *Help* to see what I can do.")


@app.get("/health")
def health():
    return {"status": "running"}
