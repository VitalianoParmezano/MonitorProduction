-- Довідники з фіксованими id. Виконується лише на порожньому томі.
-- Код розпізнає характеристики по числовому id, тому id вставляються явно,
-- а після цього лічильники послідовностей підтягуються.
-- Ці рядки не видаляються й не перестворюються: на них посилається код.

INSERT INTO tech_operation (id, name) VALUES
    (1, 'Програмування драйвера'),
    (2, 'Опір ізоляції'),
    (3, 'Опір заземлення'),
    (4, 'Перевірка роботоздатності');

INSERT INTO tech_characteristics (id, id_tech_operation, name, unit) VALUES
    (1, 1, 'Штрихкод драйвера', NULL),
    (2, 2, 'Опір ізоляції',     'МОм'),
    (3, 3, 'Опір заземлення',   'Ом'),
    (4, 4, 'Фото',              NULL),
    (5, 4, 'Напруга',           'В'),
    (6, 4, 'Струм',             'А');

SELECT setval(pg_get_serial_sequence('tech_operation', 'id'),        (SELECT max(id) FROM tech_operation));
SELECT setval(pg_get_serial_sequence('tech_characteristics', 'id'),  (SELECT max(id) FROM tech_characteristics));
