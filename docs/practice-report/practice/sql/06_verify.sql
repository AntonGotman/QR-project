CALL add_place_description('lab_place','description');
CALL scope_shelf_key();
INSERT INTO lab_place (id, room_code, shelf_code)
VALUES (3, 'R2', 'A1');
SHOW INDEX FROM lab_place;
SELECT id, room_code, shelf_code, description
FROM lab_place ORDER BY id;
