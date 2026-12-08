-- ДЕМО-ДАНІ. ПРИБРАТИ ЦЕЙ ФАЙЛ ДО ПРОДАКШНУ.
-- Знаходить довідники за назвою, а не вгадує id.

-- Моделі
INSERT INTO products (name) VALUES
    ('Світильник LED-40'),
    ('Світильник LED-60');

-- Техпроцес «Світильник LED-40»: усі чотири техоперації по порядку.
INSERT INTO tech_process (id_product, id_tech_operation, position)
SELECT p.id, o.id, ops.ord
FROM products p
CROSS JOIN (
    VALUES
        ('Програмування драйвера', 1),
        ('Опір ізоляції', 2),
        ('Опір заземлення', 3),
        ('Перевірка роботоздатності', 4)
) AS ops(name, ord)
JOIN tech_operation o ON o.name = ops.name
WHERE p.name = 'Світильник LED-40';

-- Техпроцес «Світильник LED-60»: без драйвера (перша — «Опір ізоляції»).
INSERT INTO tech_process (id_product, id_tech_operation, position)
SELECT p.id, o.id, ops.ord
FROM products p
CROSS JOIN (
    VALUES
        ('Опір ізоляції', 1),
        ('Опір заземлення', 2),
        ('Перевірка роботоздатності', 3)
) AS ops(name, ord)
JOIN tech_operation o ON o.name = ops.name
WHERE p.name = 'Світильник LED-60';

-- Норми моделі «Світильник LED-40»
INSERT INTO product_limits (id_product, id_characteristic, min_value, max_value)
SELECT p.id, c.id, 100, NULL
FROM products p, tech_characteristics c
WHERE p.name = 'Світильник LED-40' AND c.name = 'Опір ізоляції';

INSERT INTO product_limits (id_product, id_characteristic, min_value, max_value)
SELECT p.id, c.id, NULL, 0.1
FROM products p, tech_characteristics c
WHERE p.name = 'Світильник LED-40' AND c.name = 'Опір заземлення';

-- Норми моделі «Світильник LED-60»
INSERT INTO product_limits (id_product, id_characteristic, min_value, max_value)
SELECT p.id, c.id, 150, NULL
FROM products p, tech_characteristics c
WHERE p.name = 'Світильник LED-60' AND c.name = 'Опір ізоляції';

-- Відкрита партія моделі «Світильник LED-40» (план 10)
INSERT INTO batches (name, id_product, planned_qty, notes)
SELECT 'Замовлення №101', id, 10, 'Демо-партія'
FROM products WHERE name = 'Світильник LED-40';

-- Світильники в поточній партії
INSERT INTO units (barcode, id_batch) VALUES
    ('SN001', 1),
    ('SN002', 1),
    ('SN003', 1);

-- Результати: SN001 повний, SN002 не відповідає нормам по ізоляції, SN003 лише драйвер.
INSERT INTO results (id_unit, id_characteristic, value_number, value_text) VALUES
    (1, 1, NULL, 'DRV1001'),
    (1, 2, 250.5, NULL),
    (1, 3, 0.05, NULL),
    (1, 4, NULL, 'demo-photo.jpg'),
    (2, 1, NULL, 'DRV1002'),
    (2, 2, 80, NULL),
    (3, 1, NULL, 'DRV1003');
