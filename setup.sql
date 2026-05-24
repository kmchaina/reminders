-- ─────────────────────────────────────────────────────────────────────────────
-- REX — Personal Life OS
-- Run this once to set up the database
-- ─────────────────────────────────────────────────────────────────────────────

CREATE DATABASE IF NOT EXISTS rex CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE rex;

-- ─── Users ───────────────────────────────────────────────────────────────────
-- One row per WhatsApp number. Supports future multi-user (family, etc.)
CREATE TABLE IF NOT EXISTS users (
    id         INT AUTO_INCREMENT PRIMARY KEY,
    phone      VARCHAR(20)  NOT NULL UNIQUE,
    name       VARCHAR(100),
    timezone   VARCHAR(50)  DEFAULT 'UTC',
    created_at DATETIME     DEFAULT NOW()
);

-- ─── People ──────────────────────────────────────────────────────────────────
-- Contacts that matter in your life
CREATE TABLE IF NOT EXISTS people (
    id                INT AUTO_INCREMENT PRIMARY KEY,
    user_id           INT          NOT NULL,
    name              VARCHAR(100) NOT NULL,
    nickname          VARCHAR(50),
    relationship_type ENUM('family','friend','colleague','client','other') DEFAULT 'other',
    birthday          DATE,
    last_contact_date DATE,
    created_at        DATETIME DEFAULT NOW(),
    updated_at        DATETIME DEFAULT NOW() ON UPDATE NOW(),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    INDEX idx_user (user_id)
);

-- Notes about a specific person (each note is a separate entry with a timestamp)
CREATE TABLE IF NOT EXISTS person_notes (
    id         INT AUTO_INCREMENT PRIMARY KEY,
    person_id  INT  NOT NULL,
    note       TEXT NOT NULL,
    created_at DATETIME DEFAULT NOW(),
    FOREIGN KEY (person_id) REFERENCES people(id) ON DELETE CASCADE,
    INDEX idx_person (person_id)
);

-- ─── Goals ───────────────────────────────────────────────────────────────────
-- Long-term life intentions
CREATE TABLE IF NOT EXISTS goals (
    id          INT AUTO_INCREMENT PRIMARY KEY,
    user_id     INT          NOT NULL,
    title       VARCHAR(300) NOT NULL,
    description TEXT,
    category    VARCHAR(50)  DEFAULT 'personal',
    target_date DATE,
    status      ENUM('active','completed','abandoned','paused') DEFAULT 'active',
    created_at  DATETIME DEFAULT NOW(),
    updated_at  DATETIME DEFAULT NOW() ON UPDATE NOW(),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    INDEX idx_user_status (user_id, status)
);

-- Checkpoints within a goal
CREATE TABLE IF NOT EXISTS goal_milestones (
    id           INT AUTO_INCREMENT PRIMARY KEY,
    goal_id      INT          NOT NULL,
    title        VARCHAR(300) NOT NULL,
    target_date  DATE,
    status       ENUM('pending','done','skipped') DEFAULT 'pending',
    completed_at DATETIME,
    created_at   DATETIME DEFAULT NOW(),
    FOREIGN KEY (goal_id) REFERENCES goals(id) ON DELETE CASCADE,
    INDEX idx_goal (goal_id)
);

-- ─── Tasks ───────────────────────────────────────────────────────────────────
-- Daily tasks and reminders (the core of Phase 1)
CREATE TABLE IF NOT EXISTS tasks (
    id            INT AUTO_INCREMENT PRIMARY KEY,
    user_id       INT          NOT NULL,
    title         VARCHAR(500) NOT NULL,
    category      VARCHAR(50)  DEFAULT 'personal',
    remind_at     DATETIME     NOT NULL,
    repeat_type   ENUM('none','daily','weekly','monthly') DEFAULT 'none',
    status        ENUM('pending','done','partial','snoozed','skipped','cancelled') DEFAULT 'pending',
    snooze_count  INT          DEFAULT 0,
    priority      ENUM('low','medium','high') DEFAULT 'medium',
    goal_id       INT,
    person_id     INT,
    last_fired_at DATETIME,           -- prevents re-firing within same minute
    created_at    DATETIME DEFAULT NOW(),
    updated_at    DATETIME DEFAULT NOW() ON UPDATE NOW(),
    FOREIGN KEY (user_id)   REFERENCES users(id)   ON DELETE CASCADE,
    FOREIGN KEY (goal_id)   REFERENCES goals(id)   ON DELETE SET NULL,
    FOREIGN KEY (person_id) REFERENCES people(id)  ON DELETE SET NULL,
    INDEX idx_due    (remind_at, status),
    INDEX idx_user   (user_id)
);

-- Full audit trail of every task interaction
CREATE TABLE IF NOT EXISTS task_history (
    id            INT AUTO_INCREMENT PRIMARY KEY,
    task_id       INT         NOT NULL,
    event_type    ENUM('created','fired','done','partial','snoozed','skipped','cancelled','edited') NOT NULL,
    note          VARCHAR(500),
    snoozed_until DATETIME,
    created_at    DATETIME DEFAULT NOW(),
    FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE,
    INDEX idx_task (task_id)
);

-- ─── Habits ──────────────────────────────────────────────────────────────────
-- Recurring behaviors to build and track
CREATE TABLE IF NOT EXISTS habits (
    id             INT          AUTO_INCREMENT PRIMARY KEY,
    user_id        INT          NOT NULL,
    title          VARCHAR(300) NOT NULL,
    category       VARCHAR(50)  DEFAULT 'personal',
    frequency      ENUM('daily','weekly','custom') DEFAULT 'daily',
    frequency_days JSON,            -- [0,1,2,3,4] = Mon-Fri; null = every day
    check_in_time  TIME         DEFAULT '20:00:00',
    status         ENUM('active','paused','stopped') DEFAULT 'active',
    current_streak INT          DEFAULT 0,
    best_streak    INT          DEFAULT 0,
    created_at     DATETIME     DEFAULT NOW(),
    updated_at     DATETIME     DEFAULT NOW() ON UPDATE NOW(),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    INDEX idx_user_status (user_id, status)
);

-- One row per habit per day
CREATE TABLE IF NOT EXISTS habit_logs (
    id         INT AUTO_INCREMENT PRIMARY KEY,
    habit_id   INT  NOT NULL,
    log_date   DATE NOT NULL,
    status     ENUM('done','skipped','missed') NOT NULL,
    note       VARCHAR(300),
    created_at DATETIME DEFAULT NOW(),
    FOREIGN KEY (habit_id) REFERENCES habits(id) ON DELETE CASCADE,
    UNIQUE KEY unique_habit_day (habit_id, log_date)
);

-- ─── Events ──────────────────────────────────────────────────────────────────
-- Important dates: birthdays, anniversaries, deadlines, trips
CREATE TABLE IF NOT EXISTS events (
    id                 INT          AUTO_INCREMENT PRIMARY KEY,
    user_id            INT          NOT NULL,
    title              VARCHAR(300) NOT NULL,
    event_date         DATE         NOT NULL,
    event_type         ENUM('birthday','anniversary','deadline','trip','meeting','other') DEFAULT 'other',
    person_id          INT,
    remind_days_before JSON         DEFAULT '[1, 3, 7]',  -- fire reminders X days before
    repeat_yearly      BOOLEAN      DEFAULT FALSE,
    notes              TEXT,
    created_at         DATETIME     DEFAULT NOW(),
    FOREIGN KEY (user_id)   REFERENCES users(id)   ON DELETE CASCADE,
    FOREIGN KEY (person_id) REFERENCES people(id)  ON DELETE SET NULL,
    INDEX idx_user_date (user_id, event_date)
);

-- ─── Notes ───────────────────────────────────────────────────────────────────
-- Your second brain — quick captures, ideas, things to remember
CREATE TABLE IF NOT EXISTS notes (
    id         INT AUTO_INCREMENT PRIMARY KEY,
    user_id    INT  NOT NULL,
    content    TEXT NOT NULL,
    tags       JSON,           -- ["work", "client", "idea"]
    person_id  INT,
    goal_id    INT,
    task_id    INT,
    created_at DATETIME DEFAULT NOW(),
    FOREIGN KEY (user_id)   REFERENCES users(id)   ON DELETE CASCADE,
    FOREIGN KEY (person_id) REFERENCES people(id)  ON DELETE SET NULL,
    FOREIGN KEY (goal_id)   REFERENCES goals(id)   ON DELETE SET NULL,
    FOREIGN KEY (task_id)   REFERENCES tasks(id)   ON DELETE SET NULL,
    INDEX idx_user (user_id),
    FULLTEXT INDEX ft_content (content)
);

-- ─── Conversation State ───────────────────────────────────────────────────────
-- Tracks when Rex is waiting for a reply (e.g., after firing a reminder)
CREATE TABLE IF NOT EXISTS pending_replies (
    id           INT AUTO_INCREMENT PRIMARY KEY,
    phone        VARCHAR(20)  NOT NULL,
    context_type ENUM('task_status','habit_checkin','goal_checkin','onboarding','freeform') NOT NULL,
    context_id   INT,
    expires_at   DATETIME     NOT NULL,
    created_at   DATETIME     DEFAULT NOW(),
    INDEX idx_phone (phone)
);

-- ─── Weekly Reviews ───────────────────────────────────────────────────────────
-- Sunday evening summaries, stored for history
CREATE TABLE IF NOT EXISTS weekly_reviews (
    id              INT  AUTO_INCREMENT PRIMARY KEY,
    user_id         INT  NOT NULL,
    week_start      DATE NOT NULL,
    tasks_done      INT  DEFAULT 0,
    tasks_pending   INT  DEFAULT 0,
    tasks_postponed INT  DEFAULT 0,
    habits_summary  JSON,
    goals_progress  JSON,
    user_notes      TEXT,
    created_at      DATETIME DEFAULT NOW(),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    UNIQUE KEY unique_user_week (user_id, week_start)
);
