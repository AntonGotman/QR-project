SELECT MAX(CHAR_LENGTH(description)) AS max_len FROM lab_place;
ALTER TABLE lab_place MODIFY COLUMN description
  VARCHAR(500) NOT NULL DEFAULT '';
SHOW COLUMNS FROM lab_place LIKE 'description';
