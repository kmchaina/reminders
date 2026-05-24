CREATE DATABASE IF NOT EXISTS reminder_bot CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE reminder_bot;

CREATE TABLE IF NOT EXISTS reminders (
    id          INT AUTO_INCREMENT PRIMARY KEY,
    task        VARCHAR(500) NOT NULL,
    remind_at   DATETIME NOT NULL,
    repeat_type ENUM('none', 'daily', 'weekly', 'monthly') DEFAULT 'none',
    is_sent     BOOLEAN DEFAULT FALSE,
    phone       VARCHAR(20) NOT NULL,
    created_at  DATETIME DEFAULT NOW(),
    INDEX idx_due (remind_at, is_sent),
    INDEX idx_phone (phone)
);
