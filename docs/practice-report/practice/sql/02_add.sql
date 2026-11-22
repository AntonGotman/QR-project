DELIMITER //
CREATE PROCEDURE add_place_description(
  IN p_table VARCHAR(64), IN p_column VARCHAR(64))
SQL SECURITY INVOKER
BEGIN
  IF NOT (p_table <=> 'lab_place')
     OR NOT (p_column <=> 'description') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Unknown field';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema=DATABASE() AND table_name=p_table
      AND column_name=p_column
  ) THEN
    ALTER TABLE lab_place ADD COLUMN description
      VARCHAR(120) NOT NULL DEFAULT '';
  END IF;
END//
DELIMITER ;
CALL add_place_description('lab_place','description');
SHOW COLUMNS FROM lab_place LIKE 'description';
