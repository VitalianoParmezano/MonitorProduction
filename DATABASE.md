# База даних Monitor Production

Опис структури PostgreSQL 16: таблиці, поля, зв'язки, представлення та правила. Схема з дев'яти таблиць і двох представлень (розрахунок придатності та прогрес світильника). Файли ініціалізації: `db/init/01_schema.sql`, `02_reference.sql`, `03_roles.sh`. Цей файл є єдиним джерелом правди про таблиці й поля; `README.md` описує поведінку системи.

## Зміст

1. [Глосарій](#1-глосарій)
2. [Загальна ідея і правила](#2-загальна-ідея-і-правила)
3. [Схема зв'язків](#3-схема-звязків)
4. [SQL схеми (`01_schema.sql`)](#4-sql-схеми-01_schemasql)
5. [Довідники й фіксовані id (`02_reference.sql`)](#5-довідники-й-фіксовані-id-02_referencesql)
6. [Таблиці й поля](#6-таблиці-й-поля)
7. [Представлення](#7-представлення)
8. [Хто що перевіряє](#8-хто-що-перевіряє)
9. [Що не зберігається в БД](#9-що-не-зберігається-в-бд)
10. [Типові запити](#10-типові-запити)
11. [Принципи й ініціалізація](#11-принципи-й-ініціалізація)

---

## 1. Глосарій

Слова в документації й імена в БД та коді:

| В документації | В БД і коді | Що це |
|----------------|-------------|-------|
| **Технологічний процес** | таблиця `tech_process` | впорядкований список техоперацій моделі |
| **Техоперація** | таблиця `tech_operation` | один вид роботи: «Опір ізоляції», «Програмування драйвера» |
| **Тех характеристика** | таблиця `tech_characteristics` | що саме записується в техоперації: число (з одиницею), штрихкод, фото |
| **Норма** | таблиця `product_limits` | межі (мін і/або макс) моделі для числової характеристики |
| **Результат** | таблиця `results` | один записаний результат світильника по характеристиці |
| **Вердикт** | представлення `unit_verdicts` | «в нормі / поза нормою» для числових результатів |

Старі назви («ланцюжок», «техпроцес», «параметр», `steps`, `step_parameters`, `product_steps`) більше не використовуються.

## 2. Загальна ідея і правила

Модель продукції має технологічний процес (список техоперацій), у кожної техоперації є характеристики, партії випускають світильники моделі, а результати кожного світильника лежать рядками: один рядок на одну характеристику.

- Кожен запис має власний числовий `id`. Штрихкод світильника це окреме поле з `UNIQUE`.
- **Результат це або число, або текст.** У `results` завжди заповнено рівно одне з двох полів (`value_number` або `value_text`), друге `NULL`. Текст це штрихкод драйвера або шлях до фото.
- **Норми належать моделі і лежать окремою таблицею рядків**, а не колонками. Нова характеристика отримує норму без зміни схеми.
- **Придатність не зберігається.** Правило «в нормі / поза нормою» живе в одному місці, у представленні `unit_verdicts`. Зміна норми моделі одразу переоцінює всі світильники моделі, і старі теж.
- **База даних записує навіть неправильні значення** (наприклад, значення 5000 там, де чекали 500): світильник просто покажеться проблемним. Єдине, що база не приймає, це значення, які ламають порівняння (`NaN`, `Infinity`, від'ємні), текст замість числа в одному полі та порушення унікальності. Докладно в розділі 8.
- На кожну характеристику світильника один результат: повторний запис перезаписує його. Історії і лічильників спроб немає, пояснення пишуться в `units.notes`.
- Відкрита партія (`status = 'open'`) може бути лише одна або жодної, це гарантує сама БД.
- Технологічний процес **належить моделі** і в партію не копіюється: зміна процесу діє на всі партії моделі, у тому числі закриті.
- Таблиці робочих місць немає. Оператор вибирає техоперацію напряму (README).

## 3. Схема зв'язків

```
tech_operation 1──N tech_characteristics
tech_operation 1──N tech_process N──1 products 1──N batches 1──N units 1──N results N──1 tech_characteristics
products 1──N product_limits N──1 tech_characteristics
products 1──N tech_operation_instruction N──1 tech_operation
```

- `tech_characteristics.id_tech_operation` → `tech_operation.id` (при видаленні техоперації її характеристики видаляються, якщо на них немає результатів чи норм)
- `product_limits.id_product` → `products.id` (при видаленні моделі її норми видаляються), `.id_characteristic` → `tech_characteristics.id`
- `tech_process.id_product` → `products.id` (при видаленні моделі її процес видаляється), `.id_tech_operation` → `tech_operation.id`
- `tech_operation_instruction.id_product` → `products.id`, `.id_tech_operation` → `tech_operation.id` (обидва `ON DELETE CASCADE`)
- `batches.id_product` → `products.id`
- `units.id_batch` → `batches.id`
- `results.id_unit` → `units.id` (при видаленні світильника його результати видаляються), `.id_characteristic` → `tech_characteristics.id`

Модель світильника береться через партію: `units → batches → products`. Окремого `id_product` у `units` немає.

## 4. SQL схеми (`01_schema.sql`)

```sql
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
           FROM (SELECT tp.id_tech_operation
                 FROM tech_process tp
                 WHERE tp.id_product = b.id_product
                 ORDER BY tp.position DESC
                 LIMIT 1) last_op
           JOIN tech_characteristics c ON c.id_tech_operation = last_op.id_tech_operation
           JOIN results r              ON r.id_characteristic = c.id AND r.id_unit = u.id
       ) AS is_done,
       EXISTS (SELECT 1 FROM unit_verdicts v
               WHERE v.id_unit = u.id AND v.is_ok IS FALSE) AS has_defect
FROM units u
JOIN batches b ON b.id = u.id_batch;
```

## 5. Довідники й фіксовані id (`02_reference.sql`)

Код системи розпізнає характеристики по **числовому id**, тому початкові довідники вставляються з **явними id**, а після цього лічильники підтягуються. Інакше нові рядки, додані адміном, могли б отримати зайнятий id.

```sql
INSERT INTO tech_operation (id, name) VALUES
    (1, 'Програмування драйвера'),
    (2, 'Опір ізоляції'),
    (3, 'Опір заземлення'),
    (4, 'Перевірка роботоздатності');

INSERT INTO tech_characteristics (id, id_tech_operation, name, unit) VALUES
    (1, 1, 'Штрихкод драйвера', NULL),
    (2, 2, 'Опір ізоляції',     'МОм'),
    (3, 3, 'Опір заземлення',   'Ом'),
    (4, 4, 'Фото',              NULL);

SELECT setval(pg_get_serial_sequence('tech_operation', 'id'),        (SELECT max(id) FROM tech_operation));
SELECT setval(pg_get_serial_sequence('tech_characteristics', 'id'),  (SELECT max(id) FROM tech_characteristics));
```

Правила:

- **Ці рядки не видаляються й не перестворюються**, і їхні id не змінюються: на них посилається код.
- Код тримає константами: характеристика **1** (штрихкод драйвера) і характеристика **4** (фото). Будь-яка інша характеристика з заповненим `unit` обробляється як число (поле введення числа).
- Нові характеристики й техоперації додаються без зміни коду, якщо це числа (їх id генерує БД). Для нового типу введення (штрихкод, камера) потрібна зміна коду.
- Для Zigbee2MQTT (смартметр) у техоперації 4 уже є характеристики «Напруга» (id 5, В) і «Струм» (id 6, А) — це рядки `02_reference.sql`, схема не змінюється.

## 6. Таблиці й поля

### tech_operation

Техоперація: один вид роботи.

| Поле | Тип | Обов'язкове | Призначення |
|------|-----|-------------|-------------|
| `id` | BIGSERIAL, PK | так | Номер техоперації. Для початкових чотирьох зафіксований (розділ 5). |
| `name` | TEXT, UNIQUE | так | Назва для екрана й адмінки. Можна змінювати. |

### tech_characteristics

Що саме записується в техоперації.

| Поле | Тип | Обов'язкове | Призначення |
|------|-----|-------------|-------------|
| `id` | BIGSERIAL, PK | так | Номер характеристики. На неї посилаються результати й норми. Для початкових чотирьох зафіксований (розділ 5). |
| `id_tech_operation` | BIGINT, FK | так | Техоперація, до якої належить характеристика. У техоперації може бути кілька характеристик (фото, напруга, струм). |
| `name` | TEXT | так | Назва («Опір ізоляції», «Струм»). Унікальна в межах техоперації. |
| `unit` | TEXT | ні | Одиниця виміру («МОм», «Ом», «В», «А»). Заповнена означає, що характеристика числова. `NULL` означає текст (штрихкод драйвера, фото). |

### products

Модель (тип) світильника.

| Поле | Тип | Обов'язкове | Призначення |
|------|-----|-------------|-------------|
| `id` | BIGSERIAL, PK | так | Внутрішній номер моделі. |
| `name` | TEXT, UNIQUE | так | Назва моделі, наприклад «Світильник LED-40». |
| `datasheet_path` | TEXT | ні | Шлях до PDF з описом моделі відносно `uploads/datasheets/`. |

### product_limits

Норми моделі. Один рядок на пару «модель + числова характеристика».

| Поле | Тип | Обов'язкове | Призначення |
|------|-----|-------------|-------------|
| `id` | BIGSERIAL, PK | так | Номер запису. |
| `id_product` | BIGINT, FK | так | Модель. |
| `id_characteristic` | BIGINT, FK | так | Числова характеристика, для якої задано норму. |
| `min_value` | NUMERIC | ні | Нижня межа норми (включно): у нормі, якщо `значення >= min_value`. |
| `max_value` | NUMERIC | ні | Верхня межа норми (включно): у нормі, якщо `значення <= max_value`. |

- Задано лише `min_value`: перевіряється лише «не менше». Лише `max_value`: лише «не більше». Обидві: діапазон.
- Якщо рядка немає, або обидві межі порожні, вердикт `is_ok = NULL` (інтерфейс показує «норму не задано»).
- Норма не видаляється, коли техоперацію прибирають із процесу моделі: результати світильників продовжують коректно оцінюватися.
- Норма має сенс лише для числових характеристик (з `unit`). Інтерфейс показує поля норм тільки для них.

### tech_process

Технологічний процес моделі: впорядкований список техоперацій. Один рядок означає «ця техоперація входить у процес моделі на такій позиції».

| Поле | Тип | Обов'язкове | Призначення |
|------|-----|-------------|-------------|
| `id_product` | BIGINT, FK | так | Модель. Входить у первинний ключ. Видалення моделі видаляє її процес. |
| `id_tech_operation` | BIGINT, FK | так | Техоперація. Входить у первинний ключ: техоперація входить у процес моделі не більше одного разу. |
| `position` | SMALLINT, > 0 | так | Місце техоперації в списку: 1, 2, 3... Унікальне в межах моделі. |

Правила:

- **Номер не вводять руками, він дорівнює місцю в списку.** Бекенд зберігає список **цілком**: видаляє старі рядки й вставляє нові в одній транзакції (запит у розділі 10). Позиції ніколи не міняють окремим `UPDATE`, інакше `UNIQUE (id_product, position)` спрацює на проміжному стані.
- Збережений процес не порожній (мінімум одна техоперація). Нова модель спершу не має жодної, і партію для неї створити не можна, поки процес не задано.
- Зміна процесу діє одразу на всі партії моделі. Збережені результати не видаляються.
- `position` визначає порядок відображення і те, яка техоперація **створює світильники** (перша) та яка вважається **останньою** («готово»).

### tech_operation_instruction

Інструкція (PDF) до техоперації **для конкретної моделі**. Один рядок = один файл на пару «модель + техоперація»; завантажується й видаляється в адмінці, у редакторі техпроцесу моделі.

| Поле | Тип | Обов'язкове | Призначення |
|------|-----|-------------|-------------|
| `id_product` | BIGINT, FK | так | Модель. Входить у первинний ключ. Видалення моделі видаляє її інструкції. |
| `id_tech_operation` | BIGINT, FK | так | Техоперація. Входить у первинний ключ: на пару «модель + техоперація» один файл. |
| `pdf_path` | TEXT | так | Ім'я файлу відносно `uploads/instructions/` (UUID + `.pdf`), як `products.datasheet_path`. |

Правила:

- Файл лежить на диску, у БД лише шлях. Заміна інструкції перезаписує рядок (`ON CONFLICT (id_product, id_tech_operation) DO UPDATE`) і видаляє попередній файл **після** успішного запису в БД; видалення моделі прибирає файли її інструкцій (з роботи в бекенді, каскад із БД файли не чіпає).
- Ключ навмисно **не** посилається на `tech_process`: збереження техпроцесу моделі видаляє його рядки й вставляє заново, тому `FK` на `tech_process` знищував би інструкції при кожному збереженні. Рядок лишається, навіть якщо техоперацію тимчасово прибрали з процесу; у редакторі показуються інструкції лише тих техоперацій, що входять у процес.
- Інструкція не впливає на результати, вердикти й прогрес: це довідковий файл для оператора.

### batches

Партія: група світильників однієї моделі з планом і назвою.

| Поле | Тип | Обов'язкове | Призначення |
|------|-----|-------------|-------------|
| `id` | BIGSERIAL, PK | так | Автоматичний номер. В інтерфейсі «Партія №{id} — {name}». |
| `name` | TEXT | так | Назва партії (наприклад, номер замовлення). Можна редагувати. |
| `id_product` | BIGINT, FK | так | Модель світильників у партії. Одна партія це одна модель. |
| `planned_qty` | INT, ≥ 0 | так | План: скільки світильників планується виготовити. Коли світильників у партії вже не менше, нові не створюються (перевірка в бекенді, розділ 10); сам `planned_qty` можна змінювати будь-коли. `0` = «план не задано», кількість не обмежується. |
| `defect_count` | INT, ≥ 0 | так | Накопичувальна кількість збоїв: кожне збереження етапу з виміром поза нормою додає 1, повтори того самого світильника теж рахуються. Наявні замовлення починають з 0, бо давні повтори неможливо відновити з останніх результатів. |
| `status` | TEXT | так | `open` (поточна) або `closed`. За замовчуванням `open`. |
| `notes` | TEXT | ні | Вільні примітки. |
| `created_at` | TIMESTAMPTZ | так | Коли партію створено. |

Частковий унікальний індекс `one_open_batch` гарантує не більше однієї відкритої партії. Якщо два запити відкривають партію одночасно, один отримає порушення унікальності, бекенд повертає це як 409. Партії не видаляються.

### units

Один рядок на один фізичний світильник.

| Поле | Тип | Обов'язкове | Призначення |
|------|-----|-------------|-------------|
| `id` | BIGSERIAL, PK | так | Внутрішній номер. Не змінюється, навіть якщо штрихкод виправлять. |
| `barcode` | TEXT | так | Штрихкод світильника з наліпки. На робочій станції пошук виконується в межах поточного замовлення. |
| `id_batch` | BIGINT, FK | так | Замовлення, до якого належить запис світильника. |
| `notes` | TEXT | ні | Вільні примітки: що сталося, чому переробляли. Єдине місце для пояснень, бо історії результатів немає. |
| `created_at` | TIMESTAMPTZ | так | Час створення запису. |

Штрихкод драйвера і фото в `units` **не лежать**: вони є результатами (`results`) відповідних характеристик.

### results

Один рядок на одну характеристику одного світильника.

| Поле | Тип | Обов'язкове | Призначення |
|------|-----|-------------|-------------|
| `id` | BIGSERIAL, PK | так | Номер запису. |
| `id_unit` | BIGINT, FK | так | Світильник. Видалення світильника видаляє його результати. |
| `id_characteristic` | BIGINT, FK | так | Характеристика. Разом з `id_unit` унікальна: повторний запис перезаписує результат. |
| `value_number` | NUMERIC | ні | Числовий результат (≥ 0, скінченний). Для текстових характеристик `NULL`. |
| `value_text` | TEXT | ні | Текстовий результат: штрихкод драйвера (характеристика 1) або шлях до фото відносно `uploads/photos/` (характеристика 4). Для числових `NULL`. |
| `tested_at` | TIMESTAMPTZ | так | Час останнього запису. Ставить сервер, а не браузер. |

Особливості:

- Рівно одне з `value_number` і `value_text` заповнене: це гарантує `CHECK`. Тому **будь-який перезапис ставить обидва поля** (одне значення, друге `NULL`), інакше `CHECK` порушиться (запити в розділі 10).
- `UNIQUE (id_characteristic, value_text)` не дозволяє записати один штрихкод драйвера у два світильники. Переносячи драйвер на інший світильник, бекенд спершу видаляє рядок старого. Для старого світильника це те саме, що «драйвера немає».
- Той самий `UNIQUE` діє й на шляхи фото. Це не заважає, бо імена файлів це UUID.

## 7. Представлення

### unit_verdicts

Вердикт по кожному **числовому** результату. Правило оцінки живе лише тут:

- результат у нормі (`is_ok = TRUE`), якщо одночасно `min_value IS NULL OR value >= min_value` і `max_value IS NULL OR value <= max_value`;
- поза нормою (`is_ok = FALSE`), якщо якась межа порушена;
- `is_ok = NULL`, якщо для моделі й характеристики норму не задано.

| Поле | Призначення |
|------|-------------|
| `id_unit`, `barcode`, `id_batch`, `id_product` | чий це результат |
| `id_tech_operation`, `id_characteristic`, `characteristic_name`, `unit` | яка характеристика |
| `value`, `min_value`, `max_value`, `is_ok` | значення, норма і вердикт |
| `tested_at` | коли записано |

Представлення не містить рядків для світильників без числових результатів і для текстових результатів. Фільтри на кшталт «ще не пройшов техоперацію» читають `results` і `tech_process`, а не це представлення.

### unit_progress

Один рядок на світильник.

| Поле | Призначення |
|------|-------------|
| `id_unit`, `id_batch`, `id_product` | чий це прогрес |
| `is_done` | `TRUE`, якщо є результат **останньої** техоперації процесу моделі (хоч однієї її характеристики) |
| `has_defect` | `TRUE`, якщо є хоч один числовий результат з `is_ok = FALSE` |

«Готово» не враховує норму: світильник із результатом поза нормою теж може бути «готовий». Тому лічильник «готово» й лічильник «не відповідає нормам» показуються окремо.

## 8. Хто що перевіряє

База даних навмисно перевіряє мало: записує навіть неправильні значення, а інтерфейс показує проблему. Але значення, що ламають порівняння, база відсікає.

| Перевірка | Хто | Що буде |
|-----------|-----|---------|
| `value_number`, `min_value`, `max_value` ≥ 0 і скінченні (`NaN`, `Infinity` заборонені) | **БД** | помилка, рядок не записується |
| Рівно одне з `value_number` / `value_text` заповнене | **БД** | помилка |
| Унікальність штрихкоду світильника, штрихкоду драйвера, партії «відкрита» | **БД** | помилка (409) |
| Унікальність назв (модель, техоперація) і пар `(світильник, характеристика)` | **БД** | помилка |
| Число чи текст за характеристикою: якщо `unit` заповнений, потрібне число; інакше текст | **бекенд** | 422 |
| Штрихкоди не порожні, штрихкод світильника ≠ штрихкоду драйвера | **бекенд** | 422 |
| Світильник створює лише перша техоперація процесу моделі відкритої партії | **бекенд** | 404 / 409 |
| Кількість світильників партії менша за `planned_qty` (план 0 = без обмеження) | **бекенд** | 409 «План партії виконано» |
| Техоперація входить у процес моделі світильника | **бекенд** | 409 |
| `min_value <= max_value` у формі норм, норма лише для числових характеристик | **інтерфейс і бекенд** | 422 |
| PDF-інструкція: тип за вмістом (`%PDF-`) і розмір до 30 МБ; модель і техоперація існують | **бекенд** | 422 / 413 / 404 |
| Значення поза нормою (навіть абсурдно велике) | **ніхто не блокує** | записується, `is_ok = FALSE`, світильник показується проблемним |

## 9. Що не зберігається в БД

- **Придатність («ок / не ок»).** Рахується представленням `unit_verdicts`.
- **Лічильники «готово / не відповідає нормам».** Рахуються запитом щоразу (розділ 10). `planned_qty` і накопичувальний `defect_count` зберігаються у `batches`.
- **Історія і кількість спроб.** Лише останній результат характеристики, пояснення в `units.notes`.
- **Копія процесу чи норм у партії.** Партія завжди користується поточним процесом і нормами моделі.
- **Робочі місця.** Таблиці немає.
- **Журнал дій і користувачі.**
- **Час із браузера.** Усі часові мітки ставить сервер.
- **Самі файли.** У БД лише шляхи: фото — `uploads/photos/`, datasheet моделі — `uploads/datasheets/`, інструкції техоперацій — `uploads/instructions/`.

## 10. Типові запити

Усі запити з параметрами (`%s`, `%(name)s`), значення в текст SQL не підставляються. Блоки з кількома операторами нижче виконуються **окремими викликами `execute` в одній транзакції** (psycopg 3 не приймає кілька команд з параметрами в одному виклику).

**Нова партія** (одна транзакція; якщо в моделі немає жодної техоперації в процесі, повернути 422):

```sql
-- 0. перевірка: результат має бути більшим за нуль
SELECT count(*) FROM tech_process WHERE id_product = %s;
-- 1. закрити відкриту й створити нову
UPDATE batches SET status = 'closed' WHERE status = 'open';
INSERT INTO batches (name, id_product, planned_qty, notes)
VALUES (%s, %s, %s, %s) RETURNING id;
```

**Зробити поточною / закрити поточну партію:**

```sql
-- зробити поточною
UPDATE batches SET status = 'closed' WHERE status = 'open' AND id <> %s;
UPDATE batches SET status = 'open' WHERE id = %s;

-- закрити поточну
UPDATE batches SET status = 'closed' WHERE status = 'open';
```

**Зберегти технологічний процес моделі цілком** (одна транзакція; масив id техоперацій у потрібному порядку, позиція це номер у списку):

```sql
DELETE FROM tech_process WHERE id_product = %s;
INSERT INTO tech_process (id_product, id_tech_operation, position)
SELECT %s, s.op, s.ord
FROM unnest(%s::bigint[]) WITH ORDINALITY AS s(op, ord);
```

**Зберегти норму моделі** (одна межа або обидві; якщо обидві порожні, рядок видаляється):

```sql
INSERT INTO product_limits (id_product, id_characteristic, min_value, max_value)
VALUES (%s, %s, %s, %s)
ON CONFLICT (id_product, id_characteristic)
DO UPDATE SET min_value = EXCLUDED.min_value, max_value = EXCLUDED.max_value;

-- якщо обидві межі порожні:
DELETE FROM product_limits WHERE id_product = %s AND id_characteristic = %s;
```

**Процес моделі з характеристиками й нормами** (для екрана техоперації та редактора):

```sql
SELECT tp.position,
       o.id AS id_tech_operation, o.name AS operation_name,
       c.id AS id_characteristic, c.name AS characteristic_name, c.unit,
       pl.min_value, pl.max_value
FROM tech_process tp
JOIN tech_operation o        ON o.id = tp.id_tech_operation
JOIN tech_characteristics c  ON c.id_tech_operation = o.id
LEFT JOIN product_limits pl  ON pl.id_product = tp.id_product AND pl.id_characteristic = c.id
WHERE tp.id_product = %s
ORDER BY tp.position, c.id;
```

**Зберегти інструкцію (PDF) до техоперації моделі** (один файл на пару; повторне завантаження перезаписує рядок, старий файл видаляється після запису):

```sql
INSERT INTO tech_operation_instruction (id_product, id_tech_operation, pdf_path)
VALUES (%s, %s, %s)
ON CONFLICT (id_product, id_tech_operation)
DO UPDATE SET pdf_path = EXCLUDED.pdf_path;

-- прибрати інструкцію
DELETE FROM tech_operation_instruction WHERE id_product = %s AND id_tech_operation = %s;
```

**Інструкції моделі разом із техпроцесом** (для редактора техпроцесу в адмінці; лише техоперації, що входять у процес):

```sql
SELECT tp.position, i.id_tech_operation, i.pdf_path
FROM tech_process tp
JOIN tech_operation_instruction i
  ON i.id_product = tp.id_product AND i.id_tech_operation = tp.id_tech_operation
WHERE tp.id_product = %s
ORDER BY tp.position;
```

**Перша техоперація процесу моделі відкритої партії** (саме вона створює світильники):

```sql
SELECT tp.id_tech_operation, b.id AS id_batch
FROM batches b
JOIN tech_process tp ON tp.id_product = b.id_product
WHERE b.status = 'open'
ORDER BY tp.position
LIMIT 1;
```

**Техоперація «Програмування драйвера»** (одна транзакція; штрихкод світильника і штрихкод драйвера; `%(id_driver_char)s` це константа 1):

```sql
-- Перевірити штрихкод лише у відкритому замовленні; якщо його там немає,
-- створити запис у цьому замовленні на першій техоперації.
SELECT id FROM units WHERE id_batch = %(id_batch)s AND barcode = %(barcode)s;

INSERT INTO units (barcode, id_batch)
VALUES (%(barcode)s, %(id_batch)s)
RETURNING id;

-- 2. зняти драйвер з іншого світильника
DELETE FROM results
WHERE id_characteristic = %(id_driver_char)s
  AND value_text = %(driver)s
  AND id_unit <> %(id_unit)s;

-- 3. записати штрихкод драйвера (перезапис ставить обидва поля)
INSERT INTO results (id_unit, id_characteristic, value_text)
VALUES (%(id_unit)s, %(id_driver_char)s, %(driver)s)
ON CONFLICT (id_unit, id_characteristic)
DO UPDATE SET value_text = EXCLUDED.value_text, value_number = NULL, tested_at = now();
```

**Запис числового результату** (вимірювання):

```sql
INSERT INTO results (id_unit, id_characteristic, value_number)
VALUES (%s, %s, %s)
ON CONFLICT (id_unit, id_characteristic)
DO UPDATE SET value_number = EXCLUDED.value_number, value_text = NULL, tested_at = now();
```

**Запис фото** (характеристика 4; шлях відносно `uploads/photos/`; старий файл видаляється після коміту):

```sql
-- 1. прочитати старий шлях (якщо був), щоб видалити файл після коміту
SELECT value_text FROM results WHERE id_unit = %s AND id_characteristic = %s;

-- 2. записати новий шлях
INSERT INTO results (id_unit, id_characteristic, value_text)
VALUES (%s, %s, %s)
ON CONFLICT (id_unit, id_characteristic)
DO UPDATE SET value_text = EXCLUDED.value_text, value_number = NULL, tested_at = now();
```

**Картка світильника за штрихкодом** (два запити):

```sql
-- 1. світильник, партія, модель
SELECT u.id, u.barcode, u.notes, u.created_at,
       b.id AS id_batch, b.name AS batch_name, b.status AS batch_status,
       p.id AS id_product, p.name AS product_name, p.datasheet_path
FROM units u
JOIN batches b  ON b.id = u.id_batch
JOIN products p ON p.id = b.id_product
WHERE u.barcode = %s;

-- 2. усі результати (числа й текст) з нормами й вердиктом для числових
SELECT r.id_characteristic, c.id_tech_operation, o.name AS operation_name,
       c.name AS characteristic_name, c.unit,
       r.value_number, r.value_text, r.tested_at,
       v.min_value, v.max_value, v.is_ok
FROM results r
JOIN tech_characteristics c ON c.id = r.id_characteristic
JOIN tech_operation o       ON o.id = c.id_tech_operation
LEFT JOIN unit_verdicts v   ON v.id_unit = r.id_unit AND v.id_characteristic = r.id_characteristic
WHERE r.id_unit = %s
ORDER BY o.id, c.id;
```

**Готово / не відповідає нормам / розпочато / план по партії:**

```sql
SELECT b.id, b.name, b.planned_qty,
       count(u.id)                      AS started,
       count(*) FILTER (WHERE p.is_done)    AS done,
       count(*) FILTER (WHERE p.has_defect) AS with_defect
FROM batches b
LEFT JOIN units u          ON u.id_batch = b.id
LEFT JOIN unit_progress p  ON p.id_unit = u.id
WHERE b.status = 'open'     -- для довільної партії: WHERE b.id = %s; для всіх: без WHERE
GROUP BY b.id;
```

Партія без світильників дає `started = 0`, `done = 0`, `with_defect = 0`.

**Перевірка плану при створенні світильника** (`results.resolve_unit()`, у тій самій транзакції, що й запис результату):

```sql
-- 1. заблокувати рядок відкритої партії; немає рядка: 409 «Немає відкритої партії»
SELECT id, id_product, planned_qty FROM batches WHERE status = 'open' FOR UPDATE;
-- 2. «Хід» рахується окремим запитом після блокування; planned_qty > 0 AND started >= planned_qty: 409 «План партії виконано»
SELECT count(*) AS started FROM units WHERE id_batch = %s;
-- 3. світильник створює лише перша техоперація процесу моделі партії
SELECT id_tech_operation FROM tech_process WHERE id_product = %s ORDER BY position LIMIT 1;
-- 4. створення
INSERT INTO units (barcode, id_batch) VALUES (%s, %s) RETURNING id;
```

**Чи час закривати партію** (`results.close_batch_if_finished()` після запису результату, та сама транзакція):

```sql
SELECT b.id, b.planned_qty,
       (SELECT count(*) FROM units u WHERE u.id_batch = b.id)              AS started,
       (SELECT count(*) FROM units u
          JOIN unit_progress up ON up.id_unit = u.id
         WHERE u.id_batch = b.id AND up.is_done)                           AS done
FROM units t
JOIN batches b ON b.id = t.id_batch
WHERE t.id = %s AND b.status = 'open';
-- умова закриття: planned_qty > 0 і started >= planned_qty і done >= planned_qty
UPDATE batches SET status = 'closed' WHERE id = %s AND status = 'open';
```

**Світильники, що не відповідають нормам:**

```sql
SELECT barcode, characteristic_name, value, unit, min_value, max_value, tested_at
FROM unit_verdicts
WHERE is_ok IS FALSE
ORDER BY tested_at DESC;
```

## 11. Принципи й ініціалізація

- Усі багатоетапні записи (нова партія, процес моделі цілком, «Програмування драйвера», фото) виконуються в **одній транзакції**.
- Видалення моделі, на яку посилаються партії, і партій зі світильниками забороняти (409), а не каскадувати. Видалення світильника каскадує його результати (лише у вікні «База даних», з підтвердженням). Партії не видаляються.
- Нічого не видаляти й не перестворювати з початкових довідників (розділ 5).
- **Файли інструкцій.** `tech_operation_instruction.pdf_path` — ім'я файлу в `uploads/instructions/` (Nginx роздає його як `/uploads/instructions/…`). Заміна перезаписує рядок і прибирає старий файл після запису в БД; видалення моделі прибирає її файли інструкцій.
- `db/init/*.sql` і `*.sh` виконуються лише на порожньому томі. Зміни для наявної БД додаються окремими SQL-файлами в `db/migrations/` і застосовуються без видалення тому.
- **Файли ініціалізації:** `01_schema.sql` (розділ 4), `02_reference.sql` (розділ 5), `03_roles.sh`, `99_demo.sql` (демо-дані, прибирається до продакшну; знаходить довідники за назвою, а не вгадує id).
- **Роль для читання.** `03_roles.sh` створює `readonly_user` (пароль зі змінних середовища, звичайний `.sql` їх не бачить) із правом лише `SELECT`, і виконує `ALTER DEFAULT PRIVILEGES`, щоб таблиці, створені пізніше тим самим власником, теж були видимі консолі.
- **SQL-консоль** (вікно «База даних») виконує запит користувача лише так: у транзакції `READ ONLY`, після `SET LOCAL statement_timeout = '3s'`, обгорнутим у `SELECT * FROM ( <запит> ) AS q LIMIT 500`. Це блокує `;`, `SET`, `DELETE` і запис через `WITH`, а таймаут не можна скинути зсередини запиту. Таймаут, виставлений лише на роль, користувач скидає командою `SET statement_timeout = 0` (перевірено), тому на нього не покладаємося.
