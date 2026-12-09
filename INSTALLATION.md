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
   `/dev/serial/by-id/usb-...`; дізнатись: `ls -l /dev/serial/by-id/`) і
   `ZIGBEE_ADAPTER` (`zstack` для CC2531/CC2652/ZBDongle-P, `ember` для
   ZBDongle-E, також `deconz`, `zigate`, `zboss`).

2. **Створити сертифікати** у `certs/` (людина, не в репозиторії):

   ```bash
   mkdir certs
   mkcert -cert-file certs/cert.pem -key-file certs/key.pem monitor.lan
   ```

   Серверний сертифікат має містити в SAN адресу, за якою заходять
   (краще ім'я `monitor.lan`, а не IP). Корінь ЦСК додається в довірені на
   комп'ютерах лінії (у Firefox ще `security.enterprise_roots.enabled = true`).

3. **Підготувати конфігурацію Zigbee2MQTT** (файл у `data/` Z2M переписує сам,
   у git його немає, бо там мережевий ключ):

   ```bash
   mkdir -p zigbee2mqtt/data
   cp zigbee2mqtt/configuration.example.yaml zigbee2mqtt/data/configuration.yaml
   ```

   Без цього кроку Z2M підніме панель першого налаштування на порту `8080`,
   і параметри доведеться вводити в ній.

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
| `db/init/*.sql` | лише на порожньому томі: `docker compose down -v && docker compose up -d --build` (**дані буде знищено**) |
| схема на робочій БД | SQL-скрипт із `db/migrations/` застосувати вручну (`docker compose exec db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f ...`), стек не чіпати |
| `certs/*`, `uploads/*` | нічого: це томи `ro`, достатньо оновити сторінку |
| `mosquitto/config/mosquitto.conf` | `docker compose restart mosquitto` |
| `zigbee2mqtt/configuration.example.yaml` | скопіювати в `zigbee2mqtt/data/configuration.yaml` (при зупиненому Z2M) і `docker compose restart zigbee2mqtt` |

## Доступ

| Шлях | Призначення | Автентифікація |
|------|-------------|----------------|
| `/` | вхід: номер робочого місця (позиція техоперації у техпроцесі відкритої партії) | — |
| `/station/?op={id}&ws={number}` | екран техоперації | — |
| `/service/` | вікно «Перевірка» (картка за штрихкодом) | — |
| `/service-mode/` | вікно «Сервісний режим» (партії) | HTTP Basic (з `.env`) |
| `/admin/` | адмінка (моделі та техпроцеси, партії, база даних) | HTTP Basic (з `.env`) |
| `/clock/` | окреме вікно з годинником | — |
| `http://<адреса>:8080/` | панель Zigbee2MQTT (спарювання пристроїв, налаштування) | — (локальна мережа) |
| `mqtt://<адреса>:1883` | Mosquitto: брокер для Zigbee2MQTT і майбутнього смартметра | поки анонімно |

## Конфігурація

- **`.env`** — див. вище.
- **`docker-compose.yml`** — сервіси `db`, `backend`, `nginx`, `mosquitto`, `zigbee2mqtt`; порти `80` (редирект), `443`, `1883` (MQTT) і `8080` (панель Z2M); томи `pgdata` (дані БД) і `mosquitto_data` (черги й retained-повідомлення).
- **`mosquitto/config/mosquitto.conf`** — `listener 1883`, `allow_anonymous true` (перехід на `password_file` описаний у коментарях), `persistence` у `/mosquitto/data`, лог у stdout.
- **`zigbee2mqtt/data/configuration.yaml`** — робоча конфігурація шлюзу (створюється з прикладу, у git не потрапляє): `mqtt://mosquitto:1883`, `serial.port: /dev/ttyACM0`, `frontend.port: 8080`, згенеровані `pan_id`/`network_key`.
- **`nginx/default.conf`** — `client_max_body_size 10m` (фото), окремий `location` для datasheet з `30m`; `uploads/` змонтовано лише на читання.
- **`backend/app/config.py`** — шляхи до `uploads/`, ліміти файлів, таймаут SQL-консолі.

## База даних

- `db/init/*.sql` і `*.sh` виконується **лише на порожньому томі** (перший запуск):
  `01_schema.sql` (таблиці й представлення), `02_reference.sql` (техоперації й тех характеристики),
  `03_roles.sh` (роль `readonly_user`), `99_demo.sql` (демо-дані — прибрати до продакшну).
- Зміни схеми на вже працюючій БД — окремими скриптами в `db/migrations/`
  (`001_....sql`, …), застосовуються вручну.

## Бекапи

Робити одночасно:

```bash
docker compose exec db pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB" > backup.sql
tar -czf uploads.tgz uploads/
```
