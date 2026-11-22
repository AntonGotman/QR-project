CREATE DATABASE qr_practice CHARACTER SET utf8mb4;
USE qr_practice;
CREATE TABLE lab_place (
  id BIGINT PRIMARY KEY,
  room_code VARCHAR(12) NOT NULL,
  shelf_code VARCHAR(16) NOT NULL,
  is_zone BOOLEAN NOT NULL DEFAULT FALSE,
  UNIQUE KEY uq_shelf (shelf_code)
) ENGINE=InnoDB;
INSERT INTO lab_place (id, room_code, shelf_code, is_zone)
VALUES (1, 'R1', 'A1', FALSE), (2, 'R1', 'Z1', TRUE);
SELECT VERSION() AS mysql_version;
SHOW CREATE TABLE lab_place;
