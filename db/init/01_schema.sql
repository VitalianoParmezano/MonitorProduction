-- Monitor Production: схема БД (9 таблиць і 2 представлення).
-- Виконується лише на порожньому томі (docker-entrypoint-initdb.d).
-- Єдине джерело правди про таблиці й поля: DATABASE.md, розділ 4.

-- 1. Техоперація: вид роботи («Опір ізоляції», «Програмування драйвера», ...)
CREATE TABLE tech_operation (
    id   BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

-- 2. Тех характеристики: що саме записується в техоперації
CREATE TABLE tech_characteristics (
    id                BIGSERIAL PRIMARY KEY,
    id_tech_operation BIGINT NOT NULL REFERENCES tech_operation(id) ON DELETE CASCADE,
    name              TEXT NOT NULL,   -- «Опір ізоляції», «Струм», «Фото»
    unit              TEXT,            -- «МОм», «А»; NULL для тексту (штрихкод драйвера, фото)
    UNIQUE (id_tech_operation, name)
);

-- 3. Моделі
CREATE TABLE products (
    id             BIGSERIAL PRIMARY KEY,
    name           TEXT NOT NULL UNIQUE,
    datasheet_path TEXT
);

-- 4. Норми моделі: одна межа або обидві
CREATE TABLE product_limits (
    id                BIGSERIAL PRIMARY KEY,
    id_product        BIGINT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    id_characteristic BIGINT NOT NULL REFERENCES tech_characteristics(id),
    min_value         NUMERIC CHECK (min_value IS NULL OR (min_value >= 0 AND min_value < 'Infinity'::numeric)),
    max_value         NUMERIC CHECK (max_value IS NULL OR (max_value >= 0 AND max_value < 'Infinity'::numeric)),
    UNIQUE (id_product, id_characteristic)
);

-- 5. Технологічний процес моделі: впорядкований список техоперацій
CREATE TABLE tech_process (
    id_product        BIGINT   NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    id_tech_operation BIGINT   NOT NULL REFERENCES tech_operation(id),
    position          SMALLINT NOT NULL CHECK (position > 0),
    PRIMARY KEY (id_product, id_tech_operation),
    UNIQUE (id_product, position)
);

-- 6. Інструкція до техоперації для конкретної моделі (PDF).
-- Один файл на пару «модель + техоперація»; у БД лише ім'я файлу
-- відносно uploads/instructions/ (як products.datasheet_path).
CREATE TABLE tech_operation_instruction (
    id_product        BIGINT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    id_tech_operation BIGINT NOT NULL REFERENCES tech_operation(id) ON DELETE CASCADE,
    pdf_path          TEXT   NOT NULL,
    PRIMARY KEY (id_product, id_tech_operation)
);

-- 7. Партії (замовлення)
CREATE TABLE batches (
    id          BIGSERIAL PRIMARY KEY,
    name        TEXT NOT NULL,
    id_product  BIGINT NOT NULL REFERENCES products(id),
    planned_qty INT NOT NULL CHECK (planned_qty >= 0),
    defect_count INT NOT NULL DEFAULT 0 CHECK (defect_count >= 0),
    status      TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
    notes       TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- не більше однієї відкритої партії одночасно
CREATE UNIQUE INDEX one_open_batch ON batches ((true)) WHERE status = 'open';

-- 8. Фізичні світильники
CREATE TABLE units (
    id         BIGSERIAL PRIMARY KEY,
    barcode    TEXT NOT NULL,
    id_batch   BIGINT NOT NULL REFERENCES batches(id),
    notes      TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX units_batch_idx ON units(id_batch);

-- 9. Результати: один рядок на (світильник, характеристика)
CREATE TABLE results (
    id                BIGSERIAL PRIMARY KEY,
    id_unit           BIGINT NOT NULL REFERENCES units(id) ON DELETE CASCADE,
    id_characteristic BIGINT NOT NULL REFERENCES tech_characteristics(id),
    value_number      NUMERIC CHECK (value_number IS NULL OR (value_number >= 0 AND value_number < 'Infinity'::numeric)),
    value_text        TEXT,                    -- штрихкод драйвера, шлях до фото
    tested_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id_unit, id_characteristic),
    UNIQUE (id_characteristic, value_text),    -- один штрихкод драйвера не може бути в двох світильниках
    CHECK ((value_number IS NULL) <> (value_text IS NULL))   -- рівно одне з двох
);

-- Вердикт «в нормі / поза нормою»: єдине місце правила.
-- Рядки лише для числових результатів. is_ok = NULL, якщо норму не задано.
CREATE VIEW unit_verdicts AS
SELECT r.id_unit, u.barcode, u.id_batch, b.id_product,
       c.id_tech_operation, r.id_characteristic,
       c.name AS characteristic_name, c.unit,
       r.value_number AS value, pl.min_value, pl.max_value,
       CASE WHEN pl.id IS NULL OR (pl.min_value IS NULL AND pl.max_value IS NULL) THEN NULL
            ELSE (pl.min_value IS NULL OR r.value_number >= pl.min_value)
             AND (pl.max_value IS NULL OR r.value_number <= pl.max_value)
       END AS is_ok,
       r.tested_at
FROM results r
JOIN units u                 ON u.id = r.id_unit
JOIN batches b               ON b.id = u.id_batch
JOIN tech_characteristics c  ON c.id = r.id_characteristic
LEFT JOIN product_limits pl  ON pl.id_product = b.id_product AND pl.id_characteristic = r.id_characteristic
WHERE r.value_number IS NOT NULL;

-- Прогрес світильника: «готово» і «не відповідає нормам».
-- Готово = є результат останньої техоперації технологічного процесу моделі.
CREATE VIEW unit_progress AS
SELECT u.id AS id_unit, u.id_batch, b.id_product,
       EXISTS (
           SELECT 1
           FROM tech_process tp
           JOIN tech_characteristics c ON c.id_tech_operation = tp.id_tech_operation
           WHERE tp.id_product = b.id_product
       )
       AND NOT EXISTS (
           SELECT 1
           FROM tech_process tp
           JOIN tech_characteristics c ON c.id_tech_operation = tp.id_tech_operation
           WHERE tp.id_product = b.id_product
             AND NOT EXISTS (
                 SELECT 1 FROM results r
                 WHERE r.id_unit = u.id AND r.id_characteristic = c.id
             )
       )
       AND NOT EXISTS (
           SELECT 1 FROM unit_verdicts v
           WHERE v.id_unit = u.id AND v.is_ok IS FALSE
       ) AS is_done,
       EXISTS (SELECT 1 FROM unit_verdicts v
               WHERE v.id_unit = u.id AND v.is_ok IS FALSE) AS has_defect
FROM units u
JOIN batches b ON b.id = u.id_batch;
