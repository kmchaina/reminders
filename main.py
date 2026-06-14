from contextlib import asynccontextmanager
from datetime import datetime, date, timedelta
import re

from fastapi import FastAPI, Form
from fastapi.responses import PlainTextResponse
from twilio.twiml.messaging_response import MessagingResponse

from database import (
    init_db,
    get_or_create_user,
    # Tasks
    add_task, get_task, get_upcoming_tasks, delete_task,
    update_task_status, reschedule_task, complete_recurring_task,
    log_task_history, get_task_history, find_task_by_title,
    # Pending replies
    get_pending_reply, clear_pending_reply, set_pending_reply,
    # People
    add_person, get_person_by_name, get_people,
    update_person_birthday, update_person_contact,
    add_person_note, get_person_notes, get_people_for_checkin,
    # Goals
    add_goal, get_goals, get_goal_by_title,
    update_goal_status, add_goal_milestone, get_goal_milestones,
    # Habits
    add_habit, get_active_habits, get_habit_by_name,
    log_habit, update_habit_status,
    # Events
    add_event,
    # Notes
    add_note, search_notes,
    # Weekly review
    get_weekly_stats,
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


def _twiml(message: str) -> PlainTextResponse:
    resp = MessagingResponse()
    resp.message(message)
    return PlainTextResponse(str(resp), media_type="application/xml")


def _fmt_time(dt: datetime) -> str:
    return dt.strftime("%a %d %b %Y at %I:%M %p")


def _fmt_short(dt: datetime) -> str:
    return dt.strftime("%d %b at %I:%M %p")


# ─── Pending Reply Handlers ───────────────────────────────────────────────────

def _handle_task_status(body: str, pending: dict, user: dict) -> PlainTextResponse:
    reply = body.strip().lower()
    task = get_task(pending["context_id"])

    if not task:
        clear_pending_reply(user["phone"])
        return _twiml("That reminder no longer exists. Send *List* to see what's active.")

    title = task["title"]
    snooze_count = task["snooze_count"]

    if reply in {"done", "completed", "finish", "finished", "yes"}:
        if task["repeat_type"] != "none":
            complete_recurring_task(task["id"], task["repeat_type"], task["remind_at"])
        else:
            update_task_status(task["id"], "done")
        log_task_history(task["id"], "done")
        clear_pending_reply(user["phone"])
        if snooze_count >= 3:
            return _twiml(f"Finally! After {snooze_count} snooze(s), you did it. Proud of you. \n\n_{title}_")
        return _twiml(f"Done! Great work.\n\n_{title}_")

    if reply in {"partial", "partly", "halfway", "started", "in progress"}:
        log_task_history(task["id"], "partial", note="Partial progress reported")
        clear_pending_reply(user["phone"])
        # Re-schedule so it doesn't immediately re-fire (remind_at is now in the past).
        if task["repeat_type"] != "none":
            complete_recurring_task(task["id"], task["repeat_type"], task["remind_at"])
            followup = "I'll remind you at the next scheduled time."
        else:
            orig = task["remind_at"]
            next_dt = (datetime.now() + timedelta(days=1)).replace(
                hour=orig.hour, minute=orig.minute, second=0, microsecond=0
            )
            reschedule_task(task["id"], next_dt)
            followup = f"I'll check in again *{_fmt_short(next_dt)}*."
        return _twiml(f"Noted — partial progress. {followup}\n\n_{title}_")

    if reply in {"skip", "cancel", "drop", "ignore", "no"}:
        update_task_status(task["id"], "skipped")
        log_task_history(task["id"], "skipped")
        clear_pending_reply(user["phone"])
        return _twiml(f"Skipped and removed.\n\n_{title}_")

    if any(kw in reply for kw in ["snooze", "later", "tomorrow", "hour", "min", "monday",
                                   "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]):
        new_dt = parse_snooze(reply)
        if new_dt:
            reschedule_task(task["id"], new_dt, increment_snooze=True)
            log_task_history(task["id"], "snoozed", snoozed_until=new_dt)
            clear_pending_reply(user["phone"])
            new_count = snooze_count + 1
            note = f"\n\n_({new_count} snooze{'s' if new_count > 1 else ''} total on this one)_" if new_count >= 2 else ""
            return _twiml(f"Snoozed. I'll remind you *{_fmt_short(new_dt)}*.\n\n_{title}_{note}")
        return _twiml("When should I remind you?\nTry: *snooze 2h* · *snooze 30m* · *snooze tomorrow* · *snooze Monday*")

    return _twiml(
        "Reply with:\n*done* - completed\n*partial* - did some of it\n"
        "*snooze 2h* - remind me in 2 hours\n*snooze tomorrow* - tomorrow morning\n*skip* - drop it"
    )


def _handle_habit_checkin(body: str, pending: dict, user: dict) -> PlainTextResponse:
    reply = body.strip().lower()
    habit_id = pending["context_id"]
    today = date.today()

    if reply in {"yes", "done", "did it", "yep", "yup", "y"}:
        log_habit(habit_id, today, "done")
        clear_pending_reply(user["phone"])
        from database import get_active_habits
        habits = get_active_habits(user["id"])
        habit = next((h for h in habits if h["id"] == habit_id), None)
        streak = habit["current_streak"] if habit else 1
        if streak >= 7:
            return _twiml(f"Yes! {streak} day streak! You're on fire. Keep going.")
        return _twiml(f"Logged! {streak} day streak." if streak > 1 else "Logged! Keep it up.")

    if reply in {"no", "nope", "didn't", "missed", "n"}:
        log_habit(habit_id, today, "missed")
        clear_pending_reply(user["phone"])
        return _twiml("No worries. Streak resets but tomorrow is a new day. You got this.")

    if reply in {"skip", "not today"}:
        log_habit(habit_id, today, "skipped")
        clear_pending_reply(user["phone"])
        return _twiml("Skipped for today. See you tomorrow.")

    return _twiml("Reply *yes*, *no*, or *skip*.")


# ─── Webhook ──────────────────────────────────────────────────────────────────

@app.post("/webhook")
async def webhook(Body: str = Form(...), From: str = Form(...)):
    # A single bad message or a brief DB hiccup should never return a 500 to
    # Twilio (which shows the user an ugly error). Always answer gracefully.
    try:
        return _dispatch(Body, From)
    except Exception:
        import traceback
        traceback.print_exc()
        return _twiml("Something glitched on my end. Give me a second and try again.")


def _dispatch(Body: str, From: str) -> PlainTextResponse:
    phone = From.replace("whatsapp:", "")
    user = get_or_create_user(phone)

    # Check if Rex is waiting for a reply
    pending = get_pending_reply(phone)
    if pending:
        if pending["context_type"] == "task_status":
            return _handle_task_status(Body, pending, user)
        if pending["context_type"] == "habit_checkin":
            return _handle_habit_checkin(Body, pending, user)

    result = parse_message(Body)

    # ── Tasks ────────────────────────────────────────────────────────────────

    if result["action"] == "add":
        task_id = add_task(
            user_id=user["id"], title=result["task"],
            remind_at=result["remind_at"], repeat_type=result["repeat_type"],
        )
        repeat_note = f" _(repeats {result['repeat_type']})_" if result["repeat_type"] != "none" else ""
        return _twiml(
            f"Got it! I'll remind you *{_fmt_time(result['remind_at'])}*{repeat_note}:\n\n"
            f"_{result['task']}_\n\nReminder ID: #{task_id}"
        )

    if result["action"] == "list":
        tasks = get_upcoming_tasks(user["id"])
        if not tasks:
            return _twiml("You have no upcoming reminders.")
        lines = ["*Upcoming reminders:*\n"]
        for t in tasks:
            snooze = f" _(snoozed {t['snooze_count']}x)_" if t["snooze_count"] > 0 else ""
            repeat = f" {t['repeat_type']}" if t["repeat_type"] != "none" else ""
            lines.append(f"#{t['id']} - {t['title']}\n   {_fmt_short(t['remind_at'])}{repeat}{snooze}")
        return _twiml("\n\n".join(lines))

    if result["action"] == "history":
        matches = find_task_by_title(user["id"], result["search"])
        if not matches:
            return _twiml(f"Couldn't find a task matching *{result['search']}*.")
        task = matches[0]
        history = get_task_history(task["id"])
        icons = {"created": "NEW", "fired": "PING", "done": "DONE", "partial": "PART",
                 "snoozed": "ZZZ", "skipped": "SKIP", "cancelled": "X", "edited": "EDIT"}
        lines = [f"*History: {task['title']}*\n"]
        for h in history:
            icon = icons.get(h["event_type"], "-")
            when = h["created_at"].strftime("%d %b %Y %I:%M %p")
            note = f" - {h['note']}" if h.get("note") else ""
            lines.append(f"[{icon}] {when}{note}")
        return _twiml("\n".join(lines))

    if result["action"] == "delete":
        ok = delete_task(result["id"], user["id"])
        return _twiml(f"Reminder #{result['id']} deleted." if ok else f"Couldn't find reminder #{result['id']}.")

    # ── People ───────────────────────────────────────────────────────────────

    if result["action"] == "person_add":
        name, rel = result["name"], result["relationship"]
        existing = get_person_by_name(user["id"], name)
        if existing:
            return _twiml(f"I already know {name}. Say _Note about {name}: ..._ to add more info.")
        pid = add_person(user["id"], name, rel)
        return _twiml(
            f"Added *{name}* as your {rel}.\n\n"
            f"You can now:\n"
            f"• _{name}'s birthday is June 3_\n"
            f"• _Note about {name}: [something]_\n"
            f"• _I spoke to {name} today_"
        )

    if result["action"] == "person_birthday":
        name = result["name"]
        person = get_person_by_name(user["id"], name)
        if not person:
            pid = add_person(user["id"], name)
        else:
            pid = person["id"]
        bday = result["date"]
        if not bday:
            return _twiml(f"I couldn't understand that date. Try: _{name}'s birthday is June 3_")
        update_person_birthday(pid, bday)
        # Create a yearly birthday event with reminders 1, 3, 7 days before
        add_event(
            user_id=user["id"], title=f"{name}'s Birthday",
            event_date=bday, event_type="birthday",
            person_id=pid, repeat_yearly=True,
            remind_days_before=[1, 3, 7],
        )
        return _twiml(
            f"Saved! I'll remind you before *{name}'s birthday* on *{bday.strftime('%d %B')}* every year.\n"
            f"You'll get alerts 7 days, 3 days, and 1 day before."
        )

    if result["action"] == "person_note":
        name = result["name"]
        person = get_person_by_name(user["id"], name)
        if not person:
            pid = add_person(user["id"], name)
            person = {"id": pid, "name": name}
        add_person_note(person["id"], result["note"])
        return _twiml(f"Note saved about *{name}*: _{result['note']}_")

    if result["action"] == "person_info":
        name = result["name"]
        person = get_person_by_name(user["id"], name)
        if not person:
            return _twiml(f"I don't know anyone called *{name}* yet. Add them with:\n_Add {name} as my friend_")
        notes = get_person_notes(person["id"])
        lines = [f"*{person['name']}* ({person['relationship_type']})\n"]
        if person.get("birthday"):
            bday = person["birthday"]
            if isinstance(bday, datetime):
                bday = bday.date()
            lines.append(f"Birthday: {bday.strftime('%d %B')}")
        if person.get("last_contact_date"):
            lcd = person["last_contact_date"]
            if isinstance(lcd, datetime):
                lcd = lcd.date()
            days_ago = (date.today() - lcd).days
            lines.append(f"Last contact: {days_ago} days ago ({lcd.strftime('%d %b')})")
        if notes:
            lines.append("\nNotes:")
            for n in notes[:5]:
                lines.append(f"• {n['note']}")
        return _twiml("\n".join(lines))

    if result["action"] == "person_contact":
        name = result["name"]
        person = get_person_by_name(user["id"], name)
        if not person:
            pid = add_person(user["id"], name)
            person = {"id": pid, "name": name}
        update_person_contact(person["id"])
        return _twiml(f"Logged contact with *{name}* today.")

    if result["action"] == "people_list":
        people = get_people(user["id"])
        if not people:
            return _twiml("No contacts yet. Add one:\n_Add John as my friend_")
        checkin = get_people_for_checkin(user["id"], days_since=30)
        checkin_names = {p["id"] for p in checkin}
        lines = ["*Your contacts:*\n"]
        for p in people:
            flag = " [check in?]" if p["id"] in checkin_names else ""
            lines.append(f"• {p['name']} ({p['relationship_type']}){flag}")
        return _twiml("\n".join(lines))

    # ── Goals ────────────────────────────────────────────────────────────────

    if result["action"] == "goal_add":
        title = result["title"]
        target = result.get("target_date")
        gid = add_goal(user["id"], title, target_date=target)
        date_str = f" by *{target.strftime('%d %b %Y')}*" if target else ""
        return _twiml(
            f"Goal saved{date_str}:\n*{title}*\n\n"
            f"Add milestones:\n_Milestone: save $500 for {title[:20]}_"
        )

    if result["action"] == "goal_list":
        goals = get_goals(user["id"])
        if not goals:
            return _twiml("No active goals yet. Start one:\n_Goal: run a 5k by December_")
        lines = ["*Your active goals:*\n"]
        for g in goals:
            target = f" - due {g['target_date'].strftime('%d %b %Y')}" if g.get("target_date") else ""
            milestones = get_goal_milestones(g["id"])
            done = sum(1 for m in milestones if m["status"] == "done")
            ms_str = f" ({done}/{len(milestones)} milestones)" if milestones else ""
            lines.append(f"• *{g['title']}*{target}{ms_str}")
        return _twiml("\n".join(lines))

    if result["action"] == "goal_done":
        goal = get_goal_by_title(user["id"], result["search"])
        if not goal:
            return _twiml(f"Couldn't find a goal matching *{result['search']}*. Type *Goals* to see your list.")
        update_goal_status(goal["id"], "completed")
        return _twiml(f"Congratulations! Goal marked complete:\n*{goal['title']}*\n\nThat's a big one. Well done.")

    if result["action"] in {"goal_pause", "goal_abandon"}:
        goal = get_goal_by_title(user["id"], result["search"])
        if not goal:
            return _twiml(f"Couldn't find a goal matching *{result['search']}*.")
        new_status = "abandoned" if result["action"] == "goal_abandon" else "paused"
        update_goal_status(goal["id"], new_status)
        return _twiml(f"Goal *{goal['title']}* marked as {new_status}.")

    if result["action"] == "milestone_add":
        goal = get_goal_by_title(user["id"], result["goal_search"])
        if not goal:
            return _twiml(f"Couldn't find a goal matching *{result['goal_search']}*. Type *Goals* to see your list.")
        mid = add_goal_milestone(goal["id"], result["title"])
        return _twiml(f"Milestone added to *{goal['title']}*:\n_{result['title']}_")

    # ── Habits ───────────────────────────────────────────────────────────────

    if result["action"] == "habit_add":
        title = result["title"]
        freq = result["frequency"]
        checkin_time = result["check_in_time"]
        hid = add_habit(user["id"], title, freq, checkin_time)
        h, m = checkin_time.split(":")[:2]
        time_fmt = datetime.now().replace(hour=int(h), minute=int(m)).strftime("%I:%M %p")
        return _twiml(
            f"Habit started!\n*{title}*\n\n"
            f"I'll check in with you {freq} at *{time_fmt}*.\n"
            f"Reply *yes*, *no*, or *skip* when I ask."
        )

    if result["action"] == "habit_list":
        habits = get_active_habits(user["id"])
        if not habits:
            return _twiml("No active habits yet. Start one:\n_Habit: read 20 minutes every day at 9pm_")
        lines = ["*Your habits:*\n"]
        for h in habits:
            streak = f" - {h['current_streak']} day streak" if h["current_streak"] > 0 else ""
            best = f" (best: {h['best_streak']})" if h["best_streak"] > h["current_streak"] else ""
            lines.append(f"• *{h['title']}*{streak}{best}")
        return _twiml("\n".join(lines))

    if result["action"] == "habit_pause":
        habit = get_habit_by_name(user["id"], result["search"])
        if not habit:
            return _twiml(f"Couldn't find a habit matching *{result['search']}*. Type *Habits* to see your list.")
        update_habit_status(habit["id"], "paused")
        return _twiml(f"Habit *{habit['title']}* paused. Say _Habit: {habit['title']}_ to restart it.")

    # ── Notes ────────────────────────────────────────────────────────────────

    if result["action"] == "note_add":
        content = result["content"]
        person_id = None
        if result.get("person_name"):
            person = get_person_by_name(user["id"], result["person_name"])
            if person:
                person_id = person["id"]
        nid = add_note(user["id"], content, person_id=person_id)
        return _twiml(f"Noted. I'll remember that.\n\n_{content}_")

    if result["action"] == "note_search":
        query = result["query"]
        lines = []
        # Also check if the query matches a person
        person = get_person_by_name(user["id"], query)
        if person:
            notes = get_person_notes(person["id"])
            lines.append(f"*{person['name']}* ({person['relationship_type']})")
            if person.get("birthday"):
                bday = person["birthday"]
                if isinstance(bday, datetime):
                    bday = bday.date()
                lines.append(f"Birthday: {bday.strftime('%d %B')}")
            if notes:
                lines.append("Notes:")
                for n in notes[:5]:
                    lines.append(f"• {n['note']}")
        # Also search general notes
        note_results = search_notes(user["id"], query)
        if note_results:
            lines.append(f"\n*Notes mentioning '{query}':*")
            for n in note_results:
                when = n["created_at"].strftime("%d %b")
                lines.append(f"• [{when}] {n['content']}")
        if not lines:
            return _twiml(f"Nothing found for *{query}*.")
        return _twiml("\n".join(lines))

    # ── Weekly Review ─────────────────────────────────────────────────────────

    if result["action"] == "weekly_review":
        stats = get_weekly_stats(user["id"])
        lines = ["*Your week at a glance:*\n"]
        lines.append(
            f"Done: {stats['tasks_done']} tasks\n"
            f"Pending: {stats['tasks_pending']}\n"
            f"Kept postponing: {stats['tasks_postponed']}"
        )
        if stats["habits"]:
            lines.append("\n*Habits:*")
            for h in stats["habits"]:
                lines.append(f"• {h['title']}: {h['done_this_week']}/7 days, {h['streak']} day streak")
        if stats["goals"]:
            lines.append("\n*Active goals:*")
            for g in stats["goals"]:
                lines.append(f"• {g['title']}")
        if stats["upcoming_events"]:
            lines.append("\n*Coming up:*")
            for ev in stats["upcoming_events"]:
                d = ev["event_date"]
                if isinstance(d, datetime):
                    d = d.date()
                lines.append(f"• {ev['title']} - {d.strftime('%a %d %b')}")
        return _twiml("\n".join(lines))

    # ── Help ─────────────────────────────────────────────────────────────────

    if result["action"] == "help":
        return _twiml(
            "*Rex - Your Personal Life OS*\n\n"
            "*Tasks*\n"
            "Remind me at 3pm to call John\n"
            "Remind me every day at 9am to check tasks\n"
            "List / Delete #3 / History [task name]\n\n"
            "*People*\n"
            "Add Sarah as my friend\n"
            "Sarah's birthday is June 3\n"
            "Note about Sarah: she's a designer\n"
            "Tell me about Sarah\n"
            "I spoke to John today\n"
            "People\n\n"
            "*Goals*\n"
            "Goal: move out by December 2026\n"
            "Milestone: save $500 for move out goal\n"
            "Goals / I completed [goal]\n\n"
            "*Habits*\n"
            "Habit: read 20 minutes every day at 9pm\n"
            "Habits / Pause my reading habit\n\n"
            "*Notes & Memory*\n"
            "Note: server password is in Notion\n"
            "What do I know about server\n\n"
            "*Reviews*\n"
            "Weekly review"
        )

    if result["action"] == "error":
        return _twiml(f"{result['message']}")

    return _twiml("I didn't understand that. Type *Help* to see everything I can do.")


@app.get("/health")
def health():
    return {"status": "running"}
