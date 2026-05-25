from apscheduler.schedulers.background import BackgroundScheduler
from datetime import timedelta, date, datetime

from database import (
    get_due_tasks, update_task_status, complete_recurring_task,
    log_task_history, set_pending_reply,
    get_habits_due_checkin,
    get_events_due_reminder,
    get_all_users, get_weekly_stats,
)
from twilio_client import send_whatsapp_message

_scheduler = BackgroundScheduler()

_SNOOZE_PERSONALITY = [
    None, None,
    "_(Postponed once before. Just saying.)_",
    "⚠️ _3rd time now. What's going on with this one?_",
    "😐 _4 snoozes. This task clearly isn't doing itself._",
    "😤 _5 times. FIVE. We need to talk about this._",
]


def _personality_note(count: int) -> str:
    if count < len(_SNOOZE_PERSONALITY):
        return _SNOOZE_PERSONALITY[count] or ""
    return f"🤦 _{count} snoozes. At this point I think you're afraid of this task. What's the real issue?_"


# ─── Task Reminders ───────────────────────────────────────────────────────────

def _fire_reminders():
    for task in get_due_tasks():
        try:
            personality = _personality_note(task["snooze_count"])
            message = f"🔔 *Reminder #{task['id']}:*\n_{task['title']}_"
            if personality:
                message += f"\n\n{personality}"
            message += (
                "\n\n*What's the status?*\n"
                "Reply: *done* · *partial* · *snooze 2h* · *snooze tomorrow* · *skip*"
            )
            send_whatsapp_message(task["phone"], message)
            log_task_history(task["id"], "fired")
            set_pending_reply(task["phone"], "task_status", task["id"], expires_hours=24)
        except Exception as e:
            print(f"[scheduler] Task #{task['id']} failed: {e}")


# ─── Habit Check-ins ─────────────────────────────────────────────────────────

def _check_habit_checkins():
    current_hour = datetime.now().hour
    for habit in get_habits_due_checkin(current_hour):
        try:
            message = (
                f"🏃 *Habit check-in:*\n"
                f"Did you _{habit['title']}_ today?\n\n"
                f"Reply: *yes* · *no* · *skip*"
            )
            if habit["current_streak"] > 1:
                message += f"\n\n🔥 Current streak: *{habit['current_streak']} days*"
            send_whatsapp_message(habit["phone"], message)
            set_pending_reply(habit["phone"], "habit_checkin", habit["id"], expires_hours=12)
        except Exception as e:
            print(f"[scheduler] Habit #{habit['id']} check-in failed: {e}")


# ─── Birthday & Event Reminders ───────────────────────────────────────────────

def _check_event_reminders():
    today = date.today()
    for ev in get_events_due_reminder(today):
        try:
            days = ev["days_until"]
            if days == 0:
                msg = f"🎉 *Today is {ev['title']}!*"
            elif days == 1:
                msg = f"⏰ *{ev['title']} is tomorrow!*"
            else:
                msg = f"📅 *{ev['title']}* is in *{days} days* ({ev['next_date'].strftime('%d %b')})"
            if ev.get("notes"):
                msg += f"\n\n_{ev['notes']}_"
            send_whatsapp_message(ev["phone"], msg)
        except Exception as e:
            print(f"[scheduler] Event #{ev['id']} reminder failed: {e}")


# ─── Weekly Review ────────────────────────────────────────────────────────────

def _send_weekly_review():
    if datetime.now().weekday() != 6:  # Sunday only
        return
    for user in get_all_users():
        try:
            stats = get_weekly_stats(user["id"])
            lines = ["📊 *Your weekly review:*\n"]

            lines.append(
                f"✅ Tasks done: *{stats['tasks_done']}*\n"
                f"⏳ Still pending: *{stats['tasks_pending']}*\n"
                f"😅 Kept postponing: *{stats['tasks_postponed']}*"
            )

            if stats["habits"]:
                lines.append("\n🏃 *Habits this week:*")
                for h in stats["habits"]:
                    streak = f" 🔥 {h['streak']} day streak" if h["streak"] > 1 else ""
                    lines.append(f"• {h['title']}: {h['done_this_week']}/7 days{streak}")

            if stats["goals"]:
                lines.append("\n🎯 *Active goals:*")
                for g in stats["goals"]:
                    lines.append(f"• {g['title']}")

            if stats["upcoming_events"]:
                lines.append("\n📅 *Coming up this week:*")
                for ev in stats["upcoming_events"]:
                    d = ev["event_date"]
                    if isinstance(d, datetime):
                        d = d.date()
                    lines.append(f"• {ev['title']} — {d.strftime('%a %d %b')}")

            lines.append("\nWhat's the focus for next week?")
            send_whatsapp_message(user["phone"], "\n".join(lines))
        except Exception as e:
            print(f"[scheduler] Weekly review for {user['phone']} failed: {e}")


# ─── Startup / Shutdown ───────────────────────────────────────────────────────

def start_scheduler():
    _scheduler.add_job(_fire_reminders,        "interval", minutes=1,   id="reminder_check")
    _scheduler.add_job(_check_habit_checkins,  "cron",     minute=0,    id="habit_checkins")   # every hour on the hour
    _scheduler.add_job(_check_event_reminders, "cron",     hour=8, minute=0, id="event_reminders")  # 8am daily
    _scheduler.add_job(_send_weekly_review,    "cron",     hour=20, minute=0, id="weekly_review")   # 8pm daily (fires only on Sunday)
    _scheduler.start()
    print("[scheduler] Running — tasks/min, habits/hr, events 8am, review Sundays 8pm.")


def stop_scheduler():
    _scheduler.shutdown(wait=False)
