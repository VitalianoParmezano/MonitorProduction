# Встановлення та запуск

Коротка інструкція з розгортання системи Monitor Production.

## Вимоги

- Docker і Docker Compose v2.
- Власний центр сертифікації (або `mkcert`/`openssl`) для HTTPS — камера працює лише по HTTPS.
- Zigbee USB-адаптер (CC2531, CC2652, Sonoff ZBDongle-P/E тощо), якщо потрібен Zigbee2MQTT; без нього сервіс `zigbee2mqtt` не запуститься (решта стека працює).
- Вільні порти: `80`, `443` (веб), `1883` (MQTT), `8080` (панель Zigbee2MQTT).

## Розгортання

1. **Створити `.env`** з прикладу та задати реальні паролі:

   ```bash
   cp .env.example .env
   ```

   Змінні: `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`,
   `READONLY_USER`, `READONLY_PASSWORD` (роль лише для читання для SQL-консолі),
   `ADMIN_USER`, `ADMIN_PASSWORD` (HTTP Basic адмінки), `APP_TIMEZONE`,
   `ZIGBEE_DEVICE` (шлях до Zigbee USB-адаптера на хості, краще
   `/dev/serial/by-id/usb-...`; дізнатись: `ls -l /dev/serial/by-id/`). Тип
   адаптера (`zstack` для CC2531/CC2652/ZBDongle-P, `ember` для ZBDongle-E,
   також `deconz`, `zigate`, `zboss`) і решта параметрів Z2M задаються у
   `zigbee2mqtt/data/configuration.yaml`.

2. **Створити сертифікати** у `certs/` (людина, не в репозиторії):

   ```bash
   mkdir certs
   mkcert -cert-file certs/cert.pem -key-file certs/key.pem monitor.lan
   ```

   Серверний сертифікат має містити в SAN адресу, за якою заходять
   (краще ім'я `monitor.lan`, а не IP). Корінь ЦСК додається в довірені на
   комп'ютерах лінії (у Firefox ще `security.enterprise_roots.enabled = true`).

3. **Підготувати конфігурацію Zigbee2MQTT** — це єдине джерело налаштувань Z2M,
   у файлі вже є `frontend.enabled: true` (панель на `8080`) і
   `mqtt.server: mqtt://mosquitto:1883`:

   ```bash
   mkdir -p zigbee2mqtt/data
   cp zigbee2mqtt/configuration.example.yaml zigbee2mqtt/data/configuration.yaml
   ```

   Свої значення (`serial.port`, `serial.adapter`, `frontend.enabled`) правте
   саме в `zigbee2mqtt/data/configuration.yaml`. Файл має лежати в корені
   (без відступів), ключ — `enabled`, не `enable`: Z2M мовчки ігнорує
   невідомі ключі та блоки, вкладені не на корінь, тому помилку видно лише за
   відсутністю рядка `z2m: Started frontend on port 8080` у логах.
   `mqtt.server` — `mqtt://mosquitto:1883`, не `localhost`: усі сервіси в
   одній default-мережі compose, і всередині контейнера Z2M `localhost` — це
   сам Z2M.

4. **Підняти стек**:

   ```bash
   docker compose up -d --build
   ```

5. Відкрити `https://monitor.lan/`. Панель Zigbee2MQTT — `http://monitor.lan:8080/`.

## Оновлення після змін

`--build` не компілює Python і не потрібен для фронтенду. Він перезбирає **образ бекенду**, бо `backend/Dockerfile` копіює код усередину образу (`COPY app ./app`): без перезбирання контейнер працює зі старою копією файлів. `frontend/` і `nginx/default.conf` не входять в образ — вони змонтовані як `ro`-томи, тому діють одразу. Кеш шарів робить перезбирання швидким: `pip install` пропускається, поки не змінився `requirements.txt`.

| Що змінилось | Команда |
|--------------|---------|
| `frontend/**` (HTML, JS, CSS) | нічого не перезапускати: оновити сторінку в браузері (`Ctrl+F5`) |
| `backend/app/**`, `backend/requirements.txt`, `backend/Dockerfile` | `docker compose up -d --build backend` |
| `nginx/default.conf` | `docker compose restart nginx` |
| `docker-compose.yml`, `.env` | `docker compose up -d` |
| `db/init/*.sql` | лише на порожньому томі: `docker compose down -v && docker compose up -d --build` (**дані буде знищено**); окремих міграцій немає |
| `certs/*`, `uploads/*` | нічого: це томи `ro`, достатньо оновити сторінку |
| `mosquitto/config/mosquitto.conf` | `docker compose restart mosquitto` |
| `zigbee2mqtt/configuration.example.yaml` | скопіювати в `zigbee2mqtt/data/configuration.yaml` (при зупиненому Z2M) і `docker compose restart zigbee2mqtt` |

## Якщо Zigbee2MQTT не бачить брокер

У логах `z2m: Connecting to MQTT server at mqtt://localhost:1883`, далі
`MQTT failed to connect, exiting...` — у робочій конфігурації стоїть `localhost`.
Сервіси вже в одній default-мережі compose, тому достатньо вказати ім'я сервісу:

```bash
docker compose stop zigbee2mqtt
sed -i 's|mqtt://localhost:1883|mqtt://mosquitto:1883|' zigbee2mqtt/data/configuration.yaml
docker compose up -d zigbee2mqtt
```

Перевірка: `docker compose exec zigbee2mqtt getent hosts mosquitto` повертає IP
брокера, а `docker compose logs --tail 20 mosquitto` показує нове підключення
клієнта `zigbee2mqtt`.

Не видаляйте `zigbee2mqtt/data/configuration.yaml`, якщо пристрої вже спарені:
разом із файлом зникне `network_key`, і пристрої доведеться спарювати заново.
Без цього файлу Z2M створить його сам із типовими значеннями
(`mqtt://localhost:1883`, `frontend.enabled: false`), тому копіювання прикладу
перед першим запуском — обов'язковий крок.

## Якщо на екрані «Перевірка роботоздатності» немає напруги й струму

Екран опитує `GET /api/z2m/electrical` кожні 2 секунди; під числами видно
пристрій і вік даних, тож причина видна одразу («даних немає», «дані
застаріли», «офлайн»). Перевірка по черзі:

```bash
# 1. що бекенд бачить у MQTT (сирі значення пристроїв, у кожного — свої groups)
curl -k https://localhost/api/z2m/live

# 2. емуляція метра, якщо реального ще немає (напруга в мВ, струм у мА).
#    Поле model додано, щоб працював вибір за Z2M_METER_MODEL:
docker compose exec mosquitto mosquitto_pub -t "zigbee2mqtt/SmartMeter" -m '{"voltage":230500,"current":180,"model":"SGM01"}'

# 3. те саме у форматі екрана: ключі — id характеристик, значення у В/А
curl -k https://localhost/api/z2m/electrical
```

Очікувана відповідь кроку 3:
`{"available":true,"device":"SmartMeter","online":true,"stale":false,...,"values":{"5":230.5,"6":0.18}}`.

- Порожній `devices` у `/api/z2m/live` — підписник не бачить повідомлень:
  `docker compose logs backend | grep "Z2M:"` має показати `Z2M: підписник стартує …`
  і `Z2M: <пристрій> -> {...}`.
- Числа є, а на екрані прочерки — відкрито іншу техоперацію (значення
  мапляться лише на характеристики 5 і 6) або дані старші за
  `Z2M_STALE_SECONDS` (тоді під числами написано «дані застаріли»).
- У `values` числа в мВ/мА замість В/А — змініть множник у `SENSOR_GROUPS`
  (`backend/app/z2m.py`, група `meter`) і `docker compose up -d --build backend`.
- Пристрій не той (у мережі кілька Zigbee-пристроїв): вибір іде **лише за
  моделлю** — `Z2M_METER_MODEL` (підрядок без регістру в `model`/`model_id`
  із basic cluster або в полі `model` самого стану). Порожнє значення =
  перший пристрій із полями voltage/current; friendly name у виборі не
  бере участі. Подивитися, які моделі бачить бекенд:

  ```bash
  curl -k https://localhost/api/z2m/live
  docker compose exec mosquitto mosquitto_sub -t "zigbee2mqtt/bridge/devices" -C 1
  ```

  Якщо `Z2M_METER_MODEL` задано, емуляція теж має передавати модель —
  додайте `"model":"<значення Z2M_METER_MODEL>"` у payload `mosquitto_pub`.
  У логах вибір видно так: `Z2M: пристрої в мережі (3): ...`, а якщо моделі
  відповідають кілька пристроїв — попередження `під вибір підходять кілька
  пристроїв (...)`. Якщо моделі немає ні в `bridge/devices`, ні в стані —
  попередження `Z2M_METER_MODEL=... поки не застосовується` (працює
  авто-вибір). Порог застарілості змінюється `Z2M_STALE_SECONDS`
  (типово 60); після правки `.env` — `docker compose up -d backend`, змінні
  вже прокинуті в контейнер у `docker-compose.yml`.

## Якщо на екрані «Опір заземлення» немає живих показників

Екран опитує `GET /api/z2m/sensors/ground` кожні 2 секунди; поля лишаються
ручними, а кнопка «Підставити» активна лише тоді, коли є свіжі дані
(`available: true`).

```bash
# 1. що бекенд бачить у MQTT
curl -k https://localhost/api/z2m/live

# 2. емуляція вимірювача опору (значення вже в Омах)
docker compose exec mosquitto mosquitto_pub -t "zigbee2mqtt/Ground" -m '{"model":"GRD01","resistance":4.2}'

# 3. відповідь для екрана: ключ — id характеристики 3
curl -k https://localhost/api/z2m/sensors/ground
```

Очікувано: `{"group":"ground","available":true,"device":"Ground","model":"GRD01",...,"values":{"3":4.2}}`.

- `values: {}` — у повідомленні немає жодного з полів групи
  (`ground_resistance`, `earth_resistance`, `resistance`). Назву поля беріть із
  сирих `values` у `/api/z2m/live` і додайте її в `SENSOR_GROUPS` (група
  `ground`).
- Значення в мОм або кОм — поправте множник у `SENSOR_GROUPS` (`0.001` або
  `1000`) і `docker compose up -d --build backend`.
- Пристрій не вибирається — задайте модель: `Z2M_GROUND_MODEL` у `.env`
  (підрядок без регістру, friendly name не використовується). Після правки
  `.env`: `docker compose up -d backend`.
- `404` у відповіді — групи з такою назвою немає; доступні видно в тексті
  помилки (`detail`).
- `online: false` / «офлайн» на екрані — Z2M не бачить пристрій; `stale: true` —
  останній стан зі значеннями старіший за `Z2M_STALE_SECONDS`.

Порядок додавання будь-якого іншого Zigbee-пристрою (нова група, нова
характеристика, нова панель на екрані) — README, розділ 11, «Як додати новий
Zigbee-пристрій».

## Якщо не відкривається панель Zigbee2MQTT (`:8080`)

Ознака: у логах немає рядка `z2m: Started frontend on port 8080`, хоча у файлі
нібито стоїть `enabled: true`. Z2M читає `frontend` лише з **кореня** файлу і
не попереджає про зайві/невідомі ключі, тому перевірте:

```bash
docker compose exec zigbee2mqtt sh -c "grep -n -B2 -A3 'frontend' /app/data/configuration.yaml"
```

- блок має бути на початку рядка без відступів (`frontend:`), а не всередині
  `advanced:`/`serial:`/`mqtt:`;
- ключ — `enabled: true` (написане `enable: true` ігнорується без помилки);
- файл у контейнері (`/app/data/configuration.yaml`) — це саме той, який ви
  редагуєте (том `./zigbee2mqtt/data`);
- після правок: `docker compose restart zigbee2mqtt` (для `frontend.*` Z2M
  вимагає перезапуску — `requiresRestart`).

Правильний фрагмент:

```yaml
frontend:
  enabled: true
  port: 8080
```

## Доступ

| Шлях | Призначення | Автентифікація |
|------|-------------|----------------|
| `/` | вхід: номер робочої станції (позиція техоперації у техпроцесі відкритої партії) | — |
| `/station/prohramuvannia-draivera.html` | екран техоперації «Програмування драйвера» (id 1) | — |
| `/station/opir-izoliatsii.html` | екран техоперації «Опір ізоляції» (id 2) | — |
| `/station/opir-zazemlennia.html` | екран техоперації «Опір заземлення» (id 3) + живі показники вимірювача опору Z2M | — |
| `/station/perevirka-robotozdatnosti.html` | екран техоперації «Перевірка роботоздатності» (id 4) | — |
| `/service/` | вікно «Перевірка» (картка за штрихкодом) | — |
| `/service-mode/` | вікно «Замовлення» (партії, той самий компонент, що вкладка «Партії» в адмінці) | HTTP Basic (з `.env`) |
| `/admin/` | адмінка (моделі та техпроцеси, партії, база даних) | HTTP Basic (з `.env`) |
| `/clock/` | окреме вікно з годинником | — |
| `http://<адреса>:8080/` | панель Zigbee2MQTT (спарювання пристроїв, налаштування) | — (локальна мережа) |
| `mqtt://<адреса>:1883` | Mosquitto: брокер для Zigbee2MQTT і майбутнього смартметра | поки анонімно |

## Конфігурація

- **`.env`** — див. вище; окрім паролів і `ZIGBEE_DEVICE`, тут `MQTT_*` (підписник у бекенді), `Z2M_METER_MODEL` (модель смартметра — напруга/струм), `Z2M_GROUND_MODEL` (модель вимірювача опору заземлення) і `Z2M_STALE_SECONDS`. Порожня модель = автовибір першого пристрою з потрібними полями; friendly name не використовується ніколи.
- **`docker-compose.yml`** — сервіси `db`, `backend`, `nginx`, `mosquitto`, `zigbee2mqtt`; порти `80` (редирект), `443`, `1883` (MQTT) і `8080` (панель Z2M); томи `pgdata` (дані БД) і `mosquitto_data` (черги й retained-повідомлення).
- **`mosquitto/config/mosquitto.conf`** — `listener 1883`, `allow_anonymous true` (перехід на `password_file` описаний у коментарях), `persistence` у `/mosquitto/data`, лог у stdout.
- **`zigbee2mqtt/data/configuration.yaml`** — робоча конфігурація шлюзу (у git не потрапляє) і єдине джерело налаштувань Z2M: `mqtt.server: mqtt://mosquitto:1883` (ім'я сервісу в мережі compose), `serial.port`/`serial.adapter`, `frontend.enabled: true`, згенеровані `pan_id`/`network_key`. Env-змінних `ZIGBEE2MQTT_CONFIG_*` у compose немає навмисно: Z2M записує їх у цей файл при кожній зміні налаштувань, тому вони перетирали б ваші значення.
- **`nginx/default.conf`** — `client_max_body_size 10m` (фото), окремий `location` для datasheet з `30m`; `uploads/` змонтовано лише на читання.
- **`backend/app/config.py`** — шляхи до `uploads/`, ліміти файлів, таймаут SQL-консолі.

## База даних

- `db/init/*.sql` і `*.sh` виконується **лише на порожньому томі** (перший запуск):
  `01_schema.sql` (таблиці й представлення), `02_reference.sql` (техоперації й тех характеристики),
  `03_roles.sh` (роль `readonly_user`), `99_demo.sql` (демо-дані — прибрати до продакшну).
- Окремих міграцій немає: щоб застосувати зміну схеми, перестворити том
  (`docker compose down -v && docker compose up -d --build`; дані буде знищено).

## Бекапи

Робити одночасно:

```bash
docker compose exec db pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB" > backup.sql
tar -czf uploads.tgz uploads/
```
