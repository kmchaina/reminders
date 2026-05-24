import mysql.connector
from datetime import datetime, timedelta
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
    """Create all tables if they don't exist. Safe to call on every startup."""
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
            created_at DATETIME DEFAULT NOW(),
            INDEX idx_phone (phone)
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


# ─── Tasks ────────────────────────────────────────────────────────────────────

def add_task(
    user_id: int,
    title: str,
    remind_at: datetime,
    repeat_type: str,
    category: str = "personal",
    priority: str = "medium",
    goal_id: int = None,
    person_id: int = None,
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
    """Return tasks that are due and not already waiting on a reply."""
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        """SELECT t.*, u.phone, u.name as user_name, u.timezone
           FROM tasks t
           JOIN users u ON t.user_id = u.id
           WHERE t.remind_at <= NOW()
             AND t.status = 'pending'
             AND NOT EXISTS (
                 SELECT 1 FROM pending_replies pr
                 WHERE pr.context_type = 'task_status'
                   AND pr.context_id = t.id
                   AND pr.expires_at > NOW()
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
        """SELECT * FROM tasks
           WHERE user_id = %s AND status = 'pending'
           ORDER BY remind_at ASC LIMIT %s""",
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
        cur.execute(
            "UPDATE tasks SET remind_at = %s, status = 'pending' WHERE id = %s",
            (new_dt, task_id),
        )
    conn.commit()
    cur.close()
    conn.close()


def complete_recurring_task(task_id: int, repeat_type: str, remind_at: datetime):
    """Mark a recurring task done and schedule the next occurrence."""
    delta = {"daily": timedelta(days=1), "weekly": timedelta(weeks=1)}.get(repeat_type)
    if delta:
        reschedule_task(task_id, remind_at + delta)
    elif repeat_type == "monthly":
        month = remind_at.month + 1
        year = remind_at.year + (1 if month > 12 else 0)
        month = 1 if month > 12 else month
        reschedule_task(task_id, remind_at.replace(year=year, month=month))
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


# ─── Task History ─────────────────────────────────────────────────────────────

def log_task_history(
    task_id: int,
    event_type: str,
    note: str = None,
    snoozed_until: datetime = None,
):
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
    cur.execute(
        "SELECT * FROM task_history WHERE task_id = %s ORDER BY created_at ASC",
        (task_id,),
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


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


# ─── Pending Replies ──────────────────────────────────────────────────────────

def set_pending_reply(
    phone: str,
    context_type: str,
    context_id: int = None,
    expires_hours: int = 24,
):
    conn = _connect()
    cur = conn.cursor()
    # Replace any existing pending reply for this phone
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
