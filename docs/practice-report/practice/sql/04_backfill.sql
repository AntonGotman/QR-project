START TRANSACTION;
UPDATE lab_place SET description='Зона сдачи администратору'
WHERE is_zone=TRUE AND description='';
SELECT ROW_COUNT() AS changed_rows;
SELECT id, room_code, shelf_code, description
FROM lab_place ORDER BY id;
COMMIT;
