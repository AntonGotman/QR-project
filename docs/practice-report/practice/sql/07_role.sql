CREATE ROLE 'practice_reader';
GRANT SELECT (id, room_code, shelf_code)
  ON qr_practice.lab_place TO 'practice_reader';
SHOW GRANTS FOR 'practice_reader';
