import mysql.connector
from datetime import datetime
import os
from dotenv import load_dotenv

load_dotenv()


def _connect():
    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME", "reminder_bot"),
    )


def init_db():
    conn = _connect()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS reminders (
            id          INT AUTO_INCREMENT PRIMARY KEY,
            task        VARCHAR(500) NOT NULL,
            remind_at   DATETIME NOT NULL,
            repeat_type ENUM('none','daily','weekly','monthly') DEFAULT 'none',
            is_sent     BOOLEAN DEFAULT FALSE,
            phone       VARCHAR(20) NOT NULL,
            created_at  DATETIME DEFAULT NOW(),
            INDEX idx_due   (remind_at, is_sent),
            INDEX idx_phone (phone)
        )
    """)
    conn.commit()
    cur.close()
    conn.close()


def add_reminder(task: str, remind_at: datetime, repeat_type: str, phone: str) -> int:
    conn = _connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO reminders (task, remind_at, repeat_type, phone) VALUES (%s, %s, %s, %s)",
        (task, remind_at, repeat_type, phone),
    )
    conn.commit()
    rid = cur.lastrowid
    cur.close()
    conn.close()
    return rid


def get_due_reminders() -> list[dict]:
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM reminders WHERE remind_at <= NOW() AND is_sent = FALSE")
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


def mark_sent(rid: int):
    conn = _connect()
    cur = conn.cursor()
    cur.execute("UPDATE reminders SET is_sent = TRUE WHERE id = %s", (rid,))
    conn.commit()
    cur.close()
    conn.close()


def reschedule(rid: int, new_dt: datetime):
    conn = _connect()
    cur = conn.cursor()
    cur.execute("UPDATE reminders SET remind_at = %s WHERE id = %s", (new_dt, rid))
    conn.commit()
    cur.close()
    conn.close()


def get_upcoming(phone: str) -> list[dict]:
    conn = _connect()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        "SELECT * FROM reminders WHERE phone = %s AND is_sent = FALSE ORDER BY remind_at ASC LIMIT 10",
        (phone,),
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


def delete_reminder(rid: int, phone: str) -> bool:
    conn = _connect()
    cur = conn.cursor()
    cur.execute("DELETE FROM reminders WHERE id = %s AND phone = %s", (rid, phone))
    affected = cur.rowcount
    conn.commit()
    cur.close()
    conn.close()
    return affected > 0
