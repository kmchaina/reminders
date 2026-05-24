import re
import os
import dateparser
from datetime import datetime, timedelta
from dotenv import load_dotenv

load_dotenv()

_WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}

_REPEAT_MAP = {
    "daily":   ["every day", "daily", "each day", "everyday", "every morning", "every evening", "every night"],
    "weekly":  ["every week", "weekly", "each week"],
    "monthly": ["every month", "monthly", "each month"],
}

_WD_PATTERN = "|".join(_WEEKDAYS)


def _parse_clock(text: str) -> tuple[int, int] | None:
    """Convert '3pm', '10:30am', '14:00' → (hour, minute)."""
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
    return (now + timedelta(days=days_ahead)).replace(
        hour=hour, minute=minute, second=0, microsecond=0
    )


def _parse_time(text: str) -> datetime | None:
    lower = text.lower()
    now = datetime.now()

    # "in X hours"
    m = re.search(r"\bin\s+(\d+)\s+hours?\b", lower)
    if m:
        return now + timedelta(hours=int(m.group(1)))

    # "in X minutes"
    m = re.search(r"\bin\s+(\d+)\s+(?:minutes?|mins?)\b", lower)
    if m:
        return now + timedelta(minutes=int(m.group(1)))

    # "in X days"
    m = re.search(r"\bin\s+(\d+)\s+days?\b", lower)
    if m:
        return now + timedelta(days=int(m.group(1)))

    # "tomorrow [at X]"
    if "tomorrow" in lower:
        base = (now + timedelta(days=1)).replace(second=0, microsecond=0)
        clock_match = re.search(r"\bat\s+([\d:]+\s*(?:am|pm))", lower, re.IGNORECASE)
        if clock_match:
            clock = _parse_clock(clock_match.group(1))
            if clock:
                return base.replace(hour=clock[0], minute=clock[1])
        return base.replace(hour=9, minute=0)

    # "next Monday [at X]" or "[Monday] [at X]"
    wd_match = re.search(rf"\b(?:next\s+)?({_WD_PATTERN})\b", lower)
    if wd_match:
        wd = _WEEKDAYS[wd_match.group(1)]
        clock_match = re.search(r"\bat\s+([\d:]+\s*(?:am|pm))", lower, re.IGNORECASE)
        clock = _parse_clock(clock_match.group(1)) if clock_match else None
        h, mn = clock if clock else (9, 0)
        return _next_weekday(wd, h, mn)

    # "at 3pm" or just "3pm"
    clock_match = re.search(r"\bat\s+([\d:]+\s*(?:am|pm))|\b(\d{1,2}(?::\d{2})?\s*(?:am|pm))\b", lower, re.IGNORECASE)
    if clock_match:
        raw = clock_match.group(1) or clock_match.group(2)
        clock = _parse_clock(raw)
        if clock:
            dt = now.replace(hour=clock[0], minute=clock[1], second=0, microsecond=0)
            if dt <= now:
                dt += timedelta(days=1)
            return dt

    # fall back to dateparser on the time phrase only
    tz = os.getenv("TIMEZONE", "UTC")
    dt = dateparser.parse(text, settings={"PREFER_DATES_FROM": "future", "RETURN_AS_TIMEZONE_AWARE": False, "TIMEZONE": tz})
    return dt if dt and dt > now else None


def _detect_repeat(text: str) -> str:
    lower = text.lower()
    for rtype, keywords in _REPEAT_MAP.items():
        if any(kw in lower for kw in keywords):
            return rtype
    return "none"


def _extract_task(text: str) -> str | None:
    # "remind me [time stuff] to [task]"
    m = re.search(r"\bremind\s+me\b.+?\bto\b\s+(.+)", text, re.IGNORECASE | re.DOTALL)
    if m:
        return m.group(1).strip()
    # "remind me about/of [task]"
    m = re.search(r"\bremind\s+me\s+(?:about|of)\s+(.+)", text, re.IGNORECASE)
    if m:
        task = re.sub(r"\s+(?:at|on|in|tomorrow|next)\s+\S.*$", "", m.group(1), flags=re.IGNORECASE).strip()
        return task or None
    return None


def parse_snooze(text: str) -> datetime | None:
    """Parse a snooze reply like 'snooze 2h', 'snooze tomorrow', 'snooze Monday'."""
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


def parse_message(text: str) -> dict:
    clean = text.strip()
    lower = clean.lower()

    if lower in {"help", "?", "commands", "hi", "hello", "start"}:
        return {"action": "help"}

    # "list" only as a standalone command, not inside phrases like "task list"
    if re.match(r"^(list|my reminders|show reminders|what reminders)$", lower):
        return {"action": "list"}

    # "history <task name>"
    history_match = re.match(r"^history\s+(.+)$", lower)
    if history_match:
        return {"action": "history", "search": history_match.group(1).strip()}

    delete_match = re.search(r"\b(?:delete|remove|cancel)\b\s+(?:reminder\s+)?#?(\d+)", lower)
    if delete_match:
        return {"action": "delete", "id": int(delete_match.group(1))}

    if re.search(r"\bremind\s+me\b", lower):
        repeat_type = _detect_repeat(lower)
        task = _extract_task(clean)

        if not task:
            return {
                "action": "error",
                "message": "Tell me what to remind you about. Try:\n_Remind me at 3pm to call John_",
            }

        remind_at = _parse_time(clean)
        if not remind_at:
            return {
                "action": "error",
                "message": "I couldn't figure out the time. Try:\n_Remind me tomorrow at 10am to review the PR_",
            }

        return {
            "action": "add",
            "task": task,
            "remind_at": remind_at,
            "repeat_type": repeat_type,
        }

    return {"action": "unknown"}
