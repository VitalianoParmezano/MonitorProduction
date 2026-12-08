# Встановлення та запуск

Коротка інструкція з розгортання системи Monitor Production.

## Вимоги

- Docker і Docker Compose v2.
- Власний центр сертифікації (або `mkcert`/`openssl`) для HTTPS — камера працює лише по HTTPS.

## Розгортання

1. **Створити `.env`** з прикладу та задати реальні паролі:

   ```bash
   cp .env.example .env
   ```

   Змінні: `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`,
   `READONLY_USER`, `READONLY_PASSWORD` (роль лише для читання для SQL-консолі),
   `ADMIN_USER`, `ADMIN_PASSWORD` (HTTP Basic адмінки), `APP_TIMEZONE`.

2. **Створити сертифікати** у `certs/` (людина, не в репозиторії):

   ```bash
   mkdir certs
   mkcert -cert-file certs/cert.pem -key-file certs/key.pem monitor.lan
   ```

   Серверний сертифікат має містити в SAN адресу, за якою заходять
   (краще ім'я `monitor.lan`, а не IP). Корінь ЦСК додається в довірені на
   комп'ютерах лінії (у Firefox ще `security.enterprise_roots.enabled = true`).

3. **Підняти стек**:

   ```bash
   docker compose up -d --build
   ```

4. Відкрити `https://monitor.lan/`.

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

## Доступ

| Шлях | Призначення | Автентифікація |
|------|-------------|----------------|
| `/` | вхід: номер робочого місця (позиція техоперації у техпроцесі відкритої партії) | — |
| `/station/?op={id}&ws={number}` | екран техоперації | — |
| `/service/` | вікно «Перевірка» (картка за штрихкодом) | — |
| `/service-mode/` | вікно «Сервісний режим» (партії) | HTTP Basic (з `.env`) |
| `/admin/` | адмінка (моделі та техпроцеси, партії, база даних) | HTTP Basic (з `.env`) |
| `/clock/` | окреме вікно з годинником | — |

## Конфігурація

- **`.env`** — див. вище.
- **`docker-compose.yml`** — сервіси `db`, `backend`, `nginx`; порти `80` (редирект) і `443`; том `pgdata` для даних БД; закоментований блок Mosquitto `# TODO(Z2M)`.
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
