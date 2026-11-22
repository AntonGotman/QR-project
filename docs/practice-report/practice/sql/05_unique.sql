DELIMITER //
CREATE PROCEDURE scope_shelf_key()
SQL SECURITY INVOKER
BEGIN
  IF EXISTS (
    SELECT 1 FROM lab_place GROUP BY room_code, shelf_code
    HAVING COUNT(*) > 1
  ) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Duplicate shelf';
  END IF;
  IF EXISTS (
    SELECT 1 FROM information_schema.statistics
    WHERE table_schema=DATABASE() AND table_name='lab_place'
      AND index_name='uq_shelf'
  ) THEN
    ALTER TABLE lab_place DROP INDEX uq_shelf,
      ADD CONSTRAINT uq_room_shelf UNIQUE (room_code, shelf_code);
  ELSEIF NOT EXISTS (
    SELECT 1 FROM information_schema.statistics
    WHERE table_schema=DATABASE() AND table_name='lab_place'
      AND index_name='uq_room_shelf' AND non_unique=0
    GROUP BY index_name HAVING COUNT(*)=2
      AND GROUP_CONCAT(column_name ORDER BY seq_in_index)
          ='room_code,shelf_code'
  ) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Unexpected schema';
  END IF;
END//
DELIMITER ;
CALL scope_shelf_key();
