-- Run this in MySQL Workbench / mysql command line
CREATE DATABASE IF NOT EXISTS hotel_db;
USE hotel_db;

CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(50) NOT NULL UNIQUE,
    password VARCHAR(100) NOT NULL
);

INSERT INTO users (username, password) VALUES ('admin', 'admin')
ON DUPLICATE KEY UPDATE password = password;

CREATE TABLE IF NOT EXISTS advance_booking (
    recno INT AUTO_INCREMENT PRIMARY KEY,
    bookdate DATE NOT NULL,
    guestname VARCHAR(100) NOT NULL,
    place VARCHAR(100),
    phoneno VARCHAR(15) NOT NULL,
    roomno VARCHAR(10) NOT NULL,
    roomtype ENUM('Single','Double','Executive','Dormitary') NOT NULL,
    advanceamount DECIMAL(10,2) NOT NULL DEFAULT 0,
    wa_status VARCHAR(20) DEFAULT 'Pending',   -- Sent / Failed / Pending
    wa_response TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
