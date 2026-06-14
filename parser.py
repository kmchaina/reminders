import re
import os
import dateparser
from datetime import datetime, timedelta, date
from dotenv import load_dotenv

load_dotenv()

_WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}
_WD_PATTERN = "|".join(_WEEKDAYS)

_REPEAT_MAP = {
    "daily":   ["every day", "daily", "each day", "everyday", "every morning", "every evening", "every night"],
    "weekly":  ["every week", "weekly", "each week"],
    "monthly": ["every month", "monthly", "each month"],
}

_RELATIONSHIP_MAP = {
    "friend": "friend",
    "family": "family", "mum": "family", "mom": "family", "dad": "family",
    "father": "family", "mother": "family", "brother": "family", "sister": "family",
    "uncle": "family", "aunt": "family", "wife": "family", "husband": "family",
    "partner": "family", "son": "family", "daughter": "family", "cousin": "family",
    "girlfriend": "family", "boyfriend": "family",
    "colleague": "colleague", "coworker": "colleague", "boss": "colleague",
    "employee": "colleague", "workmate": "colleague", "manager": "colleague",
    "client": "client", "customer": "client",
}


def _map_relationship(word: str) -> str:
    return _RELATIONSHIP_MAP.get(word.lower(), "other")


# ─── Time Parsing ─────────────────────────────────────────────────────────────

def _parse_clock(text: str) -> tuple[int, int] | None:
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)", text, re.IGNORECASE)
    if m:
        h, mn = int(m.group(1)), int(m.group(2) or 0)
        ampm = m.group(3).lower()
        if ampm == "pm" and h != 12:
            h += 12
        elif ampm == "am" and h == 12:
            h = 0
        return h, mn
    m = re.search(r"\b(\d{2}):(\d{2})\b", text)
    if m:
        return int(m.group(1)), int(m.group(2))
    return None


def _next_weekday(wd: int, hour: int = 9, minute: int = 0) -> datetime:
    now = datetime.now()
    days_ahead = wd - now.weekday()
    if days_ahead <= 0:
        days_ahead += 7
    return (now + timedelta(days=days_ahead)).replace(hour=hour, minute=minute, second=0, microsecond=0)


def _parse_time(text: str) -> datetime | None:
    lower = text.lower()
    now = datetime.now()

    m = re.search(r"\bin\s+(\d+)\s+hours?\b", lower)
    if m:
        return now + timedelta(hours=int(m.group(1)))
    m = re.search(r"\bin\s+(\d+)\s+(?:minutes?|mins?)\b", lower)
    if m:
        return now + timedelta(minutes=int(m.group(1)))
    m = re.search(r"\bin\s+(\d+)\s+days?\b", lower)
    if m:
        return now + timedelta(days=int(m.group(1)))

    if "tomorrow" in lower:
        base = (now + timedelta(days=1)).replace(second=0, microsecond=0)
        clock_match = re.search(r"\bat\s+([\d:]+\s*(?:am|pm))", lower, re.IGNORECASE)
        if clock_match:
            clock = _parse_clock(clock_match.group(1))
            if clock:
                return base.replace(hour=clock[0], minute=clock[1])
        return base.replace(hour=9, minute=0)

    wd_match = re.search(rf"\b(?:next\s+)?({_WD_PATTERN})\b", lower)
    if wd_match:
        wd = _WEEKDAYS[wd_match.group(1)]
        clock_match = re.search(r"\bat\s+([\d:]+\s*(?:am|pm))", lower, re.IGNORECASE)
        clock = _parse_clock(clock_match.group(1)) if clock_match else None
        h, mn = clock if clock else (9, 0)
        return _next_weekday(wd, h, mn)

    clock_match = re.search(
        r"\bat\s+([\d:]+\s*(?:am|pm))|\b(\d{1,2}(?::\d{2})?\s*(?:am|pm))\b", lower, re.IGNORECASE
    )
    if clock_match:
        raw = clock_match.group(1) or clock_match.group(2)
        clock = _parse_clock(raw)
        if clock:
            dt = now.replace(hour=clock[0], minute=clock[1], second=0, microsecond=0)
            if dt <= now:
                dt += timedelta(days=1)
            return dt

    tz = os.getenv("TIMEZONE", "UTC")
    dt = dateparser.parse(
        text, settings={"PREFER_DATES_FROM": "future", "RETURN_AS_TIMEZONE_AWARE": False, "TIMEZONE": tz}
    )
    return dt if dt and dt > now else None


def _parse_date_only(text: str) -> date | None:
    """Parse a date string (no time) for birthdays, goals, etc."""
    tz = os.getenv("TIMEZONE", "UTC")
    dt = dateparser.parse(
        text, settings={"PREFER_DATES_FROM": "future", "RETURN_AS_TIMEZONE_AWARE": False, "TIMEZONE": tz}
    )
    return dt.date() if dt else None


def _detect_repeat(text: str) -> str:
    lower = text.lower()
    for rtype, keywords in _REPEAT_MAP.items():
        if any(kw in lower for kw in keywords):
            return rtype
    return "none"


def _extract_task(text: str) -> str | None:
    m = re.search(r"\bremind\s+me\b.+?\bto\b\s+(.+)", text, re.IGNORECASE | re.DOTALL)
    if m:
        return m.group(1).strip()
    m = re.search(r"\bremind\s+me\s+(?:about|of)\s+(.+)", text, re.IGNORECASE)
    if m:
        task = re.sub(r"\s+(?:at|on|in|tomorrow|next)\s+\S.*$", "", m.group(1), flags=re.IGNORECASE).strip()
        return task or None
    return None


def parse_snooze(text: str) -> datetime | None:
    lower = text.lower()
    now = datetime.now()
    m = re.search(r"(\d+)\s*h(?:ours?)?", lower)
    if m:
        return now + timedelta(hours=int(m.group(1)))
    m = re.search(r"(\d+)\s*m(?:in(?:utes?)?)?", lower)
    if m:
        return now + timedelta(minutes=int(m.group(1)))
    if "tomorrow" in lower:
        return (now + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
    for day, num in _WEEKDAYS.items():
        if day in lower:
            return _next_weekday(num, 9, 0)
    return None


# ─── People Parsing ───────────────────────────────────────────────────────────

def _parse_people_command(text: str, lower: str) -> dict | None:
    # "Add [Name] as my [relationship]" / "Add [Name], he's/she's my [relationship]"
    add_match = re.search(
        r"\badd\s+(\w+(?:\s+\w+)??)(?:\s+as\s+my|\s*,?\s+(?:he(?:\'s| is)|she(?:\'s| is)|they(?:\'re| are))\s+my)\s+(\w+)",
        text, re.IGNORECASE,
    )
    if add_match:
        name = add_match.group(1).strip().title()
        rel = _map_relationship(add_match.group(2).strip())
        return {"action": "person_add", "name": name, "relationship": rel}

    # "[Name]'s birthday is [date]"
    bday_match = re.search(r"(\w+(?:\s+\w+)?)'s\s+birthday\s+(?:is\s+)?(?:on\s+)?(.+)", text, re.IGNORECASE)
    if bday_match:
        name = bday_match.group(1).strip().title()
        date_str = bday_match.group(2).strip()
        parsed_date = _parse_date_only(date_str)
        return {"action": "person_birthday", "name": name, "date": parsed_date, "date_str": date_str}

    # "Note about [Name]: [text]"
    note_match = re.match(r"note\s+about\s+(\w+(?:\s+\w+)?):\s*(.+)", lower)
    if note_match:
        name = note_match.group(1).strip().title()
        note = text.split(":", 1)[1].strip() if ":" in text else note_match.group(2)
        return {"action": "person_note", "name": name, "note": note}

    # "Tell me about [Name]" / "Who is [Name]" / "Info on [Name]"
    info_match = re.search(
        r"(?:tell me about|info (?:on|about)|who is)\s+(\w+(?:\s+\w+)?)", lower
    )
    if info_match:
        return {"action": "person_info", "name": info_match.group(1).strip().title()}

    # "I spoke to/called/met/saw [Name]"
    contact_match = re.search(
        r"(?:i\s+(?:spoke\s+to|called|talked\s+to|met|saw|visited)|just\s+(?:spoke\s+to|called|met))\s+(\w+(?:\s+\w+)?)",
        lower,
    )
    if contact_match:
        return {"action": "person_contact", "name": contact_match.group(1).strip().title()}

    # "People" / "My contacts" / "Who should I check in with"
    if re.match(r"^(?:people|my contacts|contacts|who should i (?:check in|call|contact))$", lower):
        return {"action": "people_list"}

    return None


# ─── Goals Parsing ────────────────────────────────────────────────────────────

def _parse_goals_command(text: str, lower: str) -> dict | None:
    # "Goal: [title] by [date]" or "Goal: [title]"
    goal_match = re.match(r"goal:\s*(.+?)(?:\s+by\s+(.+))?$", lower)
    if goal_match:
        title = goal_match.group(1).strip()
        target_date = _parse_date_only(goal_match.group(2)) if goal_match.group(2) else None
        return {"action": "goal_add", "title": title, "target_date": target_date}

    # "I want to [title] by [date]"
    want_match = re.match(r"i want to\s+(.+?)\s+by\s+(.+)$", lower)
    if want_match:
        title = want_match.group(1).strip()
        target_date = _parse_date_only(want_match.group(2))
        return {"action": "goal_add", "title": title, "target_date": target_date}

    # "Milestone: [text] for [goal]" or "Milestone for [goal]: [text]"
    ms_match1 = re.match(r"milestone:\s*(.+?)\s+for\s+(.+)$", lower)
    if ms_match1:
        return {"action": "milestone_add", "title": ms_match1.group(1).strip(), "goal_search": ms_match1.group(2).strip()}
    ms_match2 = re.match(r"milestone\s+for\s+(.+?):\s*(.+)$", lower)
    if ms_match2:
        return {"action": "milestone_add", "title": ms_match2.group(2).strip(), "goal_search": ms_match2.group(1).strip()}

    # Goals list / status
    if re.match(r"^(?:goals|my goals|goal status|how are my goals(?:\s+going)?)$", lower):
        return {"action": "goal_list"}

    # "I completed [goal]" / "Done with [goal]"
    done_match = re.search(r"(?:i completed|i finished|i achieved|done with)\s+(?:my\s+)?(.+?)(?:\s+goal)?$", lower)
    if done_match:
        return {"action": "goal_done", "search": done_match.group(1).strip()}

    # "Pause my [goal] goal" / "Abandon [goal]"
    pause_match = re.search(r"(?:pause|abandon|drop)\s+(?:my\s+)?(.+?)(?:\s+goal)?$", lower)
    if pause_match and "habit" not in lower:
        action = "goal_abandon" if any(w in lower for w in ["abandon", "drop"]) else "goal_pause"
        return {"action": action, "search": pause_match.group(1).strip()}

    return None


# ─── Habits Parsing ───────────────────────────────────────────────────────────

def _parse_habits_command(text: str, lower: str) -> dict | None:
    # "Habit: [title] every day at [time]"
    habit_match = re.match(r"habit:\s*(.+?)(?:\s+every\s+(\w+))?(?:\s+at\s+([\d:apm]+))?$", lower)
    if habit_match:
        title = habit_match.group(1).strip()
        freq_word = habit_match.group(2) or "day"
        freq = "daily" if freq_word in ("day", "daily", "morning", "evening", "night") else "weekly"
        time_str = habit_match.group(3) or "20:00"
        clock = _parse_clock(time_str) or (20, 0)
        check_in_time = f"{clock[0]:02d}:{clock[1]:02d}:00"
        return {"action": "habit_add", "title": title, "frequency": freq, "check_in_time": check_in_time}

    # Habits list / streaks
    if re.match(r"^(?:habits|my habits|habit status|streaks|how are my habits(?:\s+going)?)$", lower):
        return {"action": "habit_list"}

    # "Pause my [habit] habit"
    pause_match = re.search(r"(?:pause|stop)\s+(?:my\s+)?(.+?)(?:\s+habit)?$", lower)
    if pause_match and "habit" in lower:
        return {"action": "habit_pause", "search": pause_match.group(1).strip()}

    return None


# ─── Notes Parsing ────────────────────────────────────────────────────────────

def _parse_notes_command(text: str, lower: str) -> dict | None:
    # "Note: [content]" / "Remember: [content]" / "Remember that [content]"
    note_match = re.match(r"(?:note|remember(?:\s+that)?):\s*(.+)", lower)
    if note_match:
        content = text.split(":", 1)[1].strip() if ":" in text else note_match.group(1)
        return {"action": "note_add", "content": content, "person_name": None}

    # "What do I know about [topic]" / "Search [topic]" / "Search notes for [topic]"
    search_match = re.search(r"(?:what do i know about|search(?:\s+notes?\s+for)?)\s+(.+)", lower)
    if search_match:
        return {"action": "note_search", "query": search_match.group(1).strip()}

    return None


# ─── Main Parser ──────────────────────────────────────────────────────────────

def parse_message(text: str) -> dict:
    clean = text.strip()
    lower = clean.lower()

    if lower in {"help", "?", "commands", "hi", "hello", "start"}:
        return {"action": "help"}

    if re.match(r"^(list|my reminders|show reminders|what reminders)$", lower):
        return {"action": "list"}

    if re.match(r"^(?:weekly\s*review|how was my week|week\s*summary)$", lower):
        return {"action": "weekly_review"}

    history_match = re.match(r"^history\s+(.+)$", lower)
    if history_match:
        return {"action": "history", "search": history_match.group(1).strip()}

    delete_match = re.search(r"\b(?:delete|remove|cancel)\b\s+(?:reminder\s+)?#?(\d+)", lower)
    if delete_match:
        return {"action": "delete", "id": int(delete_match.group(1))}

    # Reminders take priority: a message like "Remind me to add John as my friend"
    # must become a task, not get hijacked by the people/goals/habits parsers below.
    if re.search(r"\bremind\s+me\b", lower):
        repeat_type = _detect_repeat(lower)
        task = _extract_task(clean)
        if not task:
            return {"action": "error", "message": "Tell me what to remind you about. Try:\n_Remind me at 3pm to call John_"}
        remind_at = _parse_time(clean)
        if not remind_at:
            return {"action": "error", "message": "I couldn't figure out the time. Try:\n_Remind me tomorrow at 10am to review the PR_"}
        return {"action": "add", "task": task, "remind_at": remind_at, "repeat_type": repeat_type}

    result = _parse_people_command(clean, lower)
    if result:
        return result

    result = _parse_goals_command(clean, lower)
    if result:
        return result

    result = _parse_habits_command(clean, lower)
    if result:
        return result

    result = _parse_notes_command(clean, lower)
    if result:
        return result

    return {"action": "unknown"}
