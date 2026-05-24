from apscheduler.schedulers.background import BackgroundScheduler
from datetime import timedelta
from database import (
    get_due_tasks, update_task_status, complete_recurring_task,
    log_task_history, set_pending_reply,
)
from twilio_client import send_whatsapp_message

_scheduler = BackgroundScheduler()

_SNOOZE_PERSONALITY = [
    None,                                                                                          # 0
    None,                                                                                          # 1
    "_(You postponed this once before. Just saying.)_",                                            # 2
    "⚠️ _This is the 3rd time. What's going on with this one?_",                                   # 3
    "😐 _4 snoozes. This task clearly isn't doing itself._",                                       # 4
    "😤 _5 times. FIVE. Do we need to have a serious conversation about this?_",                   # 5
]


def _personality_note(snooze_count: int) -> str:
    if snooze_count < len(_SNOOZE_PERSONALITY):
        return _SNOOZE_PERSONALITY[snooze_count] or ""
    return f"🤦 _{snooze_count} snoozes. At this point I'm starting to wonder if you're afraid of this task. What's the real issue?_"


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
            print(f"[scheduler] Failed on task #{task['id']}: {e}")


def start_scheduler():
    _scheduler.add_job(_fire_reminders, "interval", minutes=1, id="reminder_check")
    _scheduler.start()
    print("[scheduler] Running — checks every minute.")


def stop_scheduler():
    _scheduler.shutdown(wait=False)
