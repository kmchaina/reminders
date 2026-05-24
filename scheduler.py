from apscheduler.schedulers.background import BackgroundScheduler
from datetime import timedelta
from database import get_due_reminders, mark_sent, reschedule
from twilio_client import send_whatsapp_message

_scheduler = BackgroundScheduler()


def _fire_reminders():
    for r in get_due_reminders():
        try:
            send_whatsapp_message(r["phone"], f"\U0001f514 *Reminder:*\n\n{r['task']}")
        except Exception as e:
            print(f"[scheduler] Failed to send reminder #{r['id']}: {e}")
            continue

        if r["repeat_type"] == "none":
            mark_sent(r["id"])
        elif r["repeat_type"] == "daily":
            reschedule(r["id"], r["remind_at"] + timedelta(days=1))
        elif r["repeat_type"] == "weekly":
            reschedule(r["id"], r["remind_at"] + timedelta(weeks=1))
        elif r["repeat_type"] == "monthly":
            dt = r["remind_at"]
            month = dt.month + 1
            year = dt.year + (1 if month > 12 else 0)
            month = 1 if month > 12 else month
            reschedule(r["id"], dt.replace(year=year, month=month))


def start_scheduler():
    _scheduler.add_job(_fire_reminders, "interval", minutes=1, id="reminder_check")
    _scheduler.start()
    print("[scheduler] Started — checking every minute.")


def stop_scheduler():
    _scheduler.shutdown(wait=False)
