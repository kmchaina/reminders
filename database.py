import mysql.connector
from datetime import datetime, timedelta, date
import os
import json
from dotenv import load_dotenv

load_dotenv()


def _connect():
    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME", "rex"),
    )


def init_db():
    conn = _connect()
    cur = conn.cursor()
    statements = [
        """CREATE TABLE IF NOT EXISTS users (
            id INT AUTO_INCREMENT PRIMARY KEY,
            phone VARCHAR(20) NOT NULL UNIQUE,
            name VARCHAR(100),
            timezone VARCHAR(50) DEFAULT 'UTC',
            created_at DATETIME DEFAULT NOW()
        )""",
        """CREATE TABLE IF NOT EXISTS people (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            name VARCHAR(100) NOT NULL,
            nickname VARCHAR(50),
            relationship_type ENUM('family','friend','colleague','client','other') DEFAULT 'other',
            birthday DATE,
            last_contact_date DATE,
            created_at DATETIME DEFAULT NOW(),
            updated_at DATETIME DEFAULT NOW() ON UPDATE NOW(),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )""",
        """CREATE TABLE IF NOT EXISTS person_notes (
            id INT AUTO_INCREMENT PRIMARY KEY,
            person_id INT NOT NULL,
            note TEXT NOT NULL,
            created_at DATETIME DEFAULT NOW(),
            FOREIGN KEY (person_id) REFERENCES people(id) ON DELETE CASCADE
        )""",
        """CREATE TABLE IF NOT EXISTS goals (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            title VARCHAR(300) NOT NULL,
            description TEXT,
            category VARCHAR(50) DEFAULT 'personal',
            target_date DATE,
            status ENUM('active','completed','abandoned','paused') DEFAULT 'active',
            created_at DATETIME DEFAULT NOW(),
            updated_at DATETIME DEFAULT NOW() ON UPDATE NOW(),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )""",
        """CREATE TABLE IF NOT EXISTS goal_milestones (
            id INT AUTO_INCREMENT PRIMARY KEY,
            goal_id INT NOT NULL,
            title VARCHAR(300) NOT NULL,
            target_date DATE,
            status ENUM('pending','done','skipped') DEFAULT 'pending',
            completed_at DATETIME,
            created_at DATETIME DEFAULT NOW(),
            FOREIGN KEY (goal_id) REFERENCES goals(id) ON DELETE CASCADE
        )""",
        """CREATE TABLE IF NOT EXISTS tasks (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            title VARCHAR(500) NOT NULL,
            category VARCHAR(50) DEFAULT 'personal',
            remind_at DATETIME NOT NULL,
            repeat_type ENUM('none','daily','weekly','monthly') DEFAULT 'none',
            status ENUM('pending','done','partial','snoozed','skipped','cancelled') DEFAULT 'pending',
            snooze_count INT DEFAULT 0,
            priority ENUM('low','medium','high') DEFAULT 'medium',
            goal_id INT,
            person_id INT,
            last_fired_at DATETIME,
            created_at DATETIME DEFAULT NOW(),
            updated_at DATETIME DEFAULT NOW() ON UPDATE NOW(),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (goal_id) REFERENCES goals(id) ON DELETE SET NULL,
            FOREIGN KEY (person_id) REFERENCES people(id) ON DELETE SET NULL
        )""",
        """CREATE TABLE IF NOT EXISTS task_history (
            id INT AUTO_INCREMENT PRIMARY KEY,
            task_id INT NOT NULL,
            event_type ENUM('created','fired','done','partial','snoozed','skipped','cancelled','edited') NOT NULL,
            note VARCHAR(500),
            snoozed_until DATETIME,
            created_at DATETIME DEFAULT NOW(),
            FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
        )""",
        """CREATE TABLE IF NOT EXISTS habits (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            title VARCHAR(300) NOT NULL,
            category VARCHAR(50) DEFAULT 'personal',
            frequency ENUM('daily','weekly','custom') DEFAULT 'daily',
            frequency_days JSON,
            check_in_time TIME DEFAULT '20:00:00',
            status ENUM('active','paused','stopped') DEFAULT 'active',
            current_streak INT DEFAULT 0,
            best_streak INT DEFAULT 0,
            created_at DATETIME DEFAULT NOW(),
            updated_at DATETIME DEFAULT NOW() ON UPDATE NOW(),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )""",
        """CREATE TABLE IF NOT EXISTS habit_logs (
            id INT AUTO_INCREMENT PRIMARY KEY,
            habit_id INT NOT NULL,
            log_date DATE NOT NULL,
            status ENUM('done','skipped','missed') NOT NULL,
            note VARCHAR(300),
            created_at DATETIME DEFAULT NOW(),
            FOREIGN KEY (habit_id) REFERENCES habits(id) ON DELETE CASCADE,
            UNIQUE KEY unique_habit_day (habit_id, log_date)
        )""",
        """CREATE TABLE IF NOT EXISTS events (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            title VARCHAR(300) NOT NULL,
            event_date DATE NOT NULL,
            event_type ENUM('birthday','anniversary','deadline','trip','meeting','other') DEFAULT 'other',
            person_id INT,
            remind_days_before JSON,
            repeat_yearly BOOLEAN DEFAULT FALSE,
            notes TEXT,
            created_at DATETIME DEFAULT NOW(),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (person_id) REFERENCES people(id) ON DELETE SET NULL
        )""",
        """CREATE TABLE IF NOT EXISTS notes (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            content TEXT NOT NULL,
            tags JSON,
            person_id INT,
            goal_id INT,
            task_id INT,
            created_at DATETIME DEFAULT NOW(),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (person_id) REFERENCES people(id) ON DELETE SET NULL,
            FOREIGN KEY (goal_id) REFERENCES goals(id) ON DELETE SET NULL,
            FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE SET NULL
        )""",
        """CREATE TABLE IF NOT EXISTS pending_replies (
            id INT AUTO_INCREMENT PRIMARY KEY,
            phone VARCHAR(20) NOT NULL,
            context_type ENUM('task_status','habit_checkin','goal_checkin','onboarding','freeform') NOT NULL,
            context_id INT,
            expires_at DATETIME NOT NULL,
            created_at DATETIME DEFAULT NOW()
        )""",
        """CREATE TABLE IF NOT EXISTS weekly_reviews (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            week_start DATE NOT NULL,
            tasks_done INT DEFAULT 0,
            tasks_pending INT DEFAULT 0,
            tasks_postponed INT DEFAULT 0,
            habits_summary JSON,
            goals_progress JSON,
            user_notes TEXT,
            created_at DATETIME DEFAULT NOW(),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            UNIQUE KEY unique_user_week (user_id, week_start)
        )""",
    ]
    for sql in statements:
        cur.execute(sql)
    conn.commit()
    cur.close()
    conn.close()


# ─── Users ────────────────────────────────────────────────────────────────────

def get_or_create_user(phone: str) -> dict:
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM users WHERE phone = %s", (phone,))
    user = cur.fetchone()
    if not user:
        cur.execute(
            "INSERT INTO users (phone, timezone) VALUES (%s, %s)",
            (phone, os.getenv("TIMEZONE", "UTC")),
        )
        conn.commit()
        cur.execute("SELECT * FROM users WHERE phone = %s", (phone,))
        user = cur.fetchone()
    cur.close()
    conn.close()
    return user


def get_all_users() -> list[dict]:
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM users")
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


# ─── Tasks ────────────────────────────────────────────────────────────────────

def add_task(
    user_id: int, title: str, remind_at: datetime, repeat_type: str,
    category: str = "personal", priority: str = "medium",
    goal_id: int = None, person_id: int = None,
) -> int:
    conn = _connect()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO tasks (user_id, title, category, remind_at, repeat_type, priority, goal_id, person_id)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
        (user_id, title, category, remind_at, repeat_type, priority, goal_id, person_id),
    )
    conn.commit()
    task_id = cur.lastrowid
    cur.close()
    conn.close()
    log_task_history(task_id, "created")
    return task_id


def get_due_tasks() -> list[dict]:
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        """SELECT t.*, u.phone, u.name as user_name
           FROM tasks t JOIN users u ON t.user_id = u.id
           WHERE t.remind_at <= NOW() AND t.status = 'pending'
             AND NOT EXISTS (
                 SELECT 1 FROM pending_replies pr
                 WHERE pr.context_type = 'task_status'
                   AND pr.context_id = t.id AND pr.expires_at > NOW()
             )"""
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


def get_task(task_id: int) -> dict | None:
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM tasks WHERE id = %s", (task_id,))
    row = cur.fetchone()
    cur.close()
    conn.close()
    return row


def get_upcoming_tasks(user_id: int, limit: int = 10) -> list[dict]:
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        "SELECT * FROM tasks WHERE user_id = %s AND status = 'pending' ORDER BY remind_at ASC LIMIT %s",
        (user_id, limit),
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


def update_task_status(task_id: int, status: str):
    conn = _connect()
    cur = conn.cursor()
    cur.execute("UPDATE tasks SET status = %s WHERE id = %s", (status, task_id))
    conn.commit()
    cur.close()
    conn.close()


def reschedule_task(task_id: int, new_dt: datetime, increment_snooze: bool = False):
    conn = _connect()
    cur = conn.cursor()
    if increment_snooze:
        cur.execute(
            "UPDATE tasks SET remind_at = %s, snooze_count = snooze_count + 1, status = 'pending' WHERE id = %s",
            (new_dt, task_id),
        )
    else:
        cur.execute("UPDATE tasks SET remind_at = %s, status = 'pending' WHERE id = %s", (new_dt, task_id))
    conn.commit()
    cur.close()
    conn.close()


def complete_recurring_task(task_id: int, repeat_type: str, remind_at: datetime):
    delta = {"daily": timedelta(days=1), "weekly": timedelta(weeks=1)}.get(repeat_type)
    if delta:
        reschedule_task(task_id, remind_at + delta)
    elif repeat_type == "monthly":
        month = remind_at.month + 1
        year = remind_at.year + (1 if month > 12 else 0)
        reschedule_task(task_id, remind_at.replace(year=year, month=1 if month > 12 else month))
    else:
        update_task_status(task_id, "done")


def delete_task(task_id: int, user_id: int) -> bool:
    conn = _connect()
    cur = conn.cursor()
    cur.execute("DELETE FROM tasks WHERE id = %s AND user_id = %s", (task_id, user_id))
    affected = cur.rowcount
    conn.commit()
    cur.close()
    conn.close()
    return affected > 0


def find_task_by_title(user_id: int, search: str) -> list[dict]:
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        "SELECT * FROM tasks WHERE user_id = %s AND title LIKE %s ORDER BY created_at DESC LIMIT 5",
        (user_id, f"%{search}%"),
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


# ─── Task History ─────────────────────────────────────────────────────────────

def log_task_history(task_id: int, event_type: str, note: str = None, snoozed_until: datetime = None):
    conn = _connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO task_history (task_id, event_type, note, snoozed_until) VALUES (%s, %s, %s, %s)",
        (task_id, event_type, note, snoozed_until),
    )
    conn.commit()
    cur.close()
    conn.close()


def get_task_history(task_id: int) -> list[dict]:
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM task_history WHERE task_id = %s ORDER BY created_at ASC", (task_id,))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


# ─── Pending Replies ──────────────────────────────────────────────────────────

def set_pending_reply(phone: str, context_type: str, context_id: int = None, expires_hours: int = 24):
    conn = _connect()
    cur = conn.cursor()
    cur.execute("DELETE FROM pending_replies WHERE phone = %s", (phone,))
    cur.execute(
        "INSERT INTO pending_replies (phone, context_type, context_id, expires_at) VALUES (%s, %s, %s, %s)",
        (phone, context_type, context_id, datetime.now() + timedelta(hours=expires_hours)),
    )
    conn.commit()
    cur.close()
    conn.close()


def get_pending_reply(phone: str) -> dict | None:
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        "SELECT * FROM pending_replies WHERE phone = %s AND expires_at > NOW() ORDER BY created_at DESC LIMIT 1",
        (phone,),
    )
    row = cur.fetchone()
    cur.close()
    conn.close()
    return row


def clear_pending_reply(phone: str):
    conn = _connect()
    cur = conn.cursor()
    cur.execute("DELETE FROM pending_replies WHERE phone = %s", (phone,))
    conn.commit()
    cur.close()
    conn.close()


# ─── People ───────────────────────────────────────────────────────────────────

def add_person(user_id: int, name: str, relationship_type: str = "other", nickname: str = None) -> int:
    conn = _connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO people (user_id, name, nickname, relationship_type) VALUES (%s, %s, %s, %s)",
        (user_id, name, nickname, relationship_type),
    )
    conn.commit()
    pid = cur.lastrowid
    cur.close()
    conn.close()
    return pid


def get_person_by_name(user_id: int, name: str) -> dict | None:
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        "SELECT * FROM people WHERE user_id = %s AND (name LIKE %s OR nickname LIKE %s) LIMIT 1",
        (user_id, f"%{name}%", f"%{name}%"),
    )
    row = cur.fetchone()
    cur.close()
    conn.close()
    return row


def get_people(user_id: int) -> list[dict]:
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM people WHERE user_id = %s ORDER BY name ASC", (user_id,))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


def update_person_birthday(person_id: int, bday: date):
    conn = _connect()
    cur = conn.cursor()
    cur.execute("UPDATE people SET birthday = %s WHERE id = %s", (bday, person_id))
    conn.commit()
    cur.close()
    conn.close()


def update_person_contact(person_id: int, contact_date: date = None):
    conn = _connect()
    cur = conn.cursor()
    cur.execute(
        "UPDATE people SET last_contact_date = %s WHERE id = %s",
        (contact_date or date.today(), person_id),
    )
    conn.commit()
    cur.close()
    conn.close()


def add_person_note(person_id: int, note: str):
    conn = _connect()
    cur = conn.cursor()
    cur.execute("INSERT INTO person_notes (person_id, note) VALUES (%s, %s)", (person_id, note))
    conn.commit()
    cur.close()
    conn.close()


def get_person_notes(person_id: int) -> list[dict]:
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM person_notes WHERE person_id = %s ORDER BY created_at DESC", (person_id,))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


def get_people_for_checkin(user_id: int, days_since: int = 30) -> list[dict]:
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        """SELECT * FROM people WHERE user_id = %s
           AND (last_contact_date IS NULL OR last_contact_date < DATE_SUB(CURDATE(), INTERVAL %s DAY))
           ORDER BY last_contact_date ASC""",
        (user_id, days_since),
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


# ─── Goals ────────────────────────────────────────────────────────────────────

def add_goal(user_id: int, title: str, category: str = "personal", target_date: date = None) -> int:
    conn = _connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO goals (user_id, title, category, target_date) VALUES (%s, %s, %s, %s)",
        (user_id, title, category, target_date),
    )
    conn.commit()
    gid = cur.lastrowid
    cur.close()
    conn.close()
    return gid


def get_goals(user_id: int, status: str = "active") -> list[dict]:
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        "SELECT * FROM goals WHERE user_id = %s AND status = %s ORDER BY created_at DESC",
        (user_id, status),
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


def get_goal_by_title(user_id: int, search: str) -> dict | None:
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        "SELECT * FROM goals WHERE user_id = %s AND title LIKE %s ORDER BY created_at DESC LIMIT 1",
        (user_id, f"%{search}%"),
    )
    row = cur.fetchone()
    cur.close()
    conn.close()
    return row


def update_goal_status(goal_id: int, status: str):
    conn = _connect()
    cur = conn.cursor()
    cur.execute("UPDATE goals SET status = %s WHERE id = %s", (status, goal_id))
    conn.commit()
    cur.close()
    conn.close()


def add_goal_milestone(goal_id: int, title: str, target_date: date = None) -> int:
    conn = _connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO goal_milestones (goal_id, title, target_date) VALUES (%s, %s, %s)",
        (goal_id, title, target_date),
    )
    conn.commit()
    mid = cur.lastrowid
    cur.close()
    conn.close()
    return mid


def get_goal_milestones(goal_id: int) -> list[dict]:
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM goal_milestones WHERE goal_id = %s ORDER BY created_at ASC", (goal_id,))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


def get_goals_needing_attention(user_id: int, inactive_days: int = 21) -> list[dict]:
    """Goals with no task activity in X days."""
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        """SELECT g.* FROM goals g
           WHERE g.user_id = %s AND g.status = 'active'
             AND NOT EXISTS (
                 SELECT 1 FROM tasks t
                 WHERE t.goal_id = g.id AND t.updated_at >= DATE_SUB(NOW(), INTERVAL %s DAY)
             )""",
        (user_id, inactive_days),
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


# ─── Habits ───────────────────────────────────────────────────────────────────

def add_habit(
    user_id: int, title: str, frequency: str = "daily",
    check_in_time: str = "20:00:00", category: str = "personal",
) -> int:
    conn = _connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO habits (user_id, title, category, frequency, check_in_time) VALUES (%s, %s, %s, %s, %s)",
        (user_id, title, category, frequency, check_in_time),
    )
    conn.commit()
    hid = cur.lastrowid
    cur.close()
    conn.close()
    return hid


def get_active_habits(user_id: int) -> list[dict]:
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        "SELECT * FROM habits WHERE user_id = %s AND status = 'active' ORDER BY created_at ASC",
        (user_id,),
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


def get_habit_by_name(user_id: int, name: str) -> dict | None:
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        "SELECT * FROM habits WHERE user_id = %s AND title LIKE %s LIMIT 1",
        (user_id, f"%{name}%"),
    )
    row = cur.fetchone()
    cur.close()
    conn.close()
    return row


def get_habits_due_checkin(current_hour: int) -> list[dict]:
    """Habits whose check_in_time falls in the current hour and haven't been logged today."""
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        """SELECT h.*, u.phone
           FROM habits h JOIN users u ON h.user_id = u.id
           WHERE h.status = 'active'
             AND HOUR(h.check_in_time) = %s
             AND NOT EXISTS (
                 SELECT 1 FROM habit_logs hl
                 WHERE hl.habit_id = h.id AND hl.log_date = CURDATE()
             )""",
        (current_hour,),
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


def log_habit(habit_id: int, log_date: date, status: str, note: str = None):
    conn = _connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO habit_logs (habit_id, log_date, status, note) VALUES (%s, %s, %s, %s) "
        "ON DUPLICATE KEY UPDATE status = %s, note = %s",
        (habit_id, log_date, status, note, status, note),
    )
    conn.commit()
    cur.close()
    conn.close()
    _update_habit_streak(habit_id, log_date, status)


def _update_habit_streak(habit_id: int, log_date: date, log_status: str):
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    if log_status == "done":
        yesterday = log_date - timedelta(days=1)
        cur.execute(
            "SELECT status FROM habit_logs WHERE habit_id = %s AND log_date = %s",
            (habit_id, yesterday),
        )
        prev = cur.fetchone()
        cur.execute("SELECT current_streak FROM habits WHERE id = %s", (habit_id,))
        h = cur.fetchone()
        new_streak = (h["current_streak"] + 1) if (prev and prev["status"] == "done") else 1
        cur.execute(
            "UPDATE habits SET current_streak = %s, best_streak = GREATEST(best_streak, %s) WHERE id = %s",
            (new_streak, new_streak, habit_id),
        )
    else:
        cur.execute("UPDATE habits SET current_streak = 0 WHERE id = %s", (habit_id,))
    conn.commit()
    cur.close()
    conn.close()


def update_habit_status(habit_id: int, status: str):
    conn = _connect()
    cur = conn.cursor()
    cur.execute("UPDATE habits SET status = %s WHERE id = %s", (status, habit_id))
    conn.commit()
    cur.close()
    conn.close()


def get_habit_logs(habit_id: int, days: int = 7) -> list[dict]:
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        "SELECT * FROM habit_logs WHERE habit_id = %s AND log_date >= DATE_SUB(CURDATE(), INTERVAL %s DAY) ORDER BY log_date DESC",
        (habit_id, days),
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


# ─── Events ───────────────────────────────────────────────────────────────────

def add_event(
    user_id: int, title: str, event_date: date, event_type: str = "other",
    person_id: int = None, repeat_yearly: bool = False,
    remind_days_before: list = None, notes: str = None,
) -> int:
    if remind_days_before is None:
        remind_days_before = [1, 3, 7]
    conn = _connect()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO events (user_id, title, event_date, event_type, person_id, repeat_yearly, remind_days_before, notes)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
        (user_id, title, event_date, event_type, person_id, repeat_yearly, json.dumps(remind_days_before), notes),
    )
    conn.commit()
    eid = cur.lastrowid
    cur.close()
    conn.close()
    return eid


def get_events_due_reminder(today: date) -> list[dict]:
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        """SELECT e.*, u.phone, p.name as person_name
           FROM events e
           JOIN users u ON e.user_id = u.id
           LEFT JOIN people p ON e.person_id = p.id""",
    )
    all_events = cur.fetchall()
    cur.close()
    conn.close()

    due = []
    for ev in all_events:
        remind_days = json.loads(ev["remind_days_before"]) if ev["remind_days_before"] else [1, 3, 7]
        event_date = ev["event_date"]
        if isinstance(event_date, datetime):
            event_date = event_date.date()

        if ev["repeat_yearly"]:
            # Use current year's date, or next year's if already passed
            try:
                this_year = event_date.replace(year=today.year)
            except ValueError:
                this_year = event_date.replace(year=today.year, day=28)
            next_date = this_year if this_year >= today else this_year.replace(year=today.year + 1)
        else:
            next_date = event_date

        days_until = (next_date - today).days
        if days_until in remind_days or days_until == 0:
            ev["next_date"] = next_date
            ev["days_until"] = days_until
            due.append(ev)

    return due


def get_upcoming_events(user_id: int, days: int = 60) -> list[dict]:
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        """SELECT e.*, p.name as person_name FROM events e
           LEFT JOIN people p ON e.person_id = p.id
           WHERE e.user_id = %s AND e.event_date >= CURDATE()
             AND e.event_date <= DATE_ADD(CURDATE(), INTERVAL %s DAY)
           ORDER BY e.event_date ASC""",
        (user_id, days),
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


# ─── Notes ────────────────────────────────────────────────────────────────────

def add_note(user_id: int, content: str, person_id: int = None, goal_id: int = None, tags: list = None) -> int:
    conn = _connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO notes (user_id, content, person_id, goal_id, tags) VALUES (%s, %s, %s, %s, %s)",
        (user_id, content, person_id, goal_id, json.dumps(tags or [])),
    )
    conn.commit()
    nid = cur.lastrowid
    cur.close()
    conn.close()
    return nid


def search_notes(user_id: int, query: str) -> list[dict]:
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        "SELECT n.*, p.name as person_name FROM notes n LEFT JOIN people p ON n.person_id = p.id "
        "WHERE n.user_id = %s AND n.content LIKE %s ORDER BY n.created_at DESC LIMIT 10",
        (user_id, f"%{query}%"),
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


# ─── Weekly Review ─────────────────────────────────────────────────────────────

def get_weekly_stats(user_id: int) -> dict:
    conn = _connect()
    cur = conn.cursor(dictionary=True)

    cur.execute(
        """SELECT
             SUM(status = 'done') as done,
             SUM(status = 'pending') as pending,
             SUM(snooze_count >= 2) as postponed
           FROM tasks WHERE user_id = %s
             AND updated_at >= DATE_SUB(NOW(), INTERVAL 7 DAY)""",
        (user_id,),
    )
    task_stats = cur.fetchone()

    cur.execute(
        "SELECT * FROM habits WHERE user_id = %s AND status = 'active'",
        (user_id,),
    )
    habits = cur.fetchall()

    habit_summaries = []
    for h in habits:
        cur.execute(
            "SELECT COUNT(*) as done_count FROM habit_logs WHERE habit_id = %s "
            "AND log_date >= DATE_SUB(CURDATE(), INTERVAL 7 DAY) AND status = 'done'",
            (h["id"],),
        )
        hlog = cur.fetchone()
        habit_summaries.append({
            "title": h["title"],
            "streak": h["current_streak"],
            "done_this_week": hlog["done_count"],
        })

    cur.execute(
        "SELECT * FROM goals WHERE user_id = %s AND status = 'active' ORDER BY created_at DESC LIMIT 5",
        (user_id,),
    )
    goals = cur.fetchall()

    # Upcoming birthdays/events next 7 days
    cur.execute(
        """SELECT title, event_date FROM events
           WHERE user_id = %s AND event_date BETWEEN CURDATE() AND DATE_ADD(CURDATE(), INTERVAL 7 DAY)""",
        (user_id,),
    )
    upcoming_events = cur.fetchall()

    cur.close()
    conn.close()

    return {
        "tasks_done": task_stats["done"] or 0,
        "tasks_pending": task_stats["pending"] or 0,
        "tasks_postponed": task_stats["postponed"] or 0,
        "habits": habit_summaries,
        "goals": [{"title": g["title"], "status": g["status"]} for g in goals],
        "upcoming_events": upcoming_events,
    }
