#!/bin/sh
set -e
# Роль лише для читання (readonly_user). Пароль беруть зі змінних середовища (.env),
# бо звичайний .sql їх не бачить. Виконується лише на порожньому томі.

if [ -n "$READONLY_USER" ] && [ -n "$READONLY_PASSWORD" ]; then
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<SQL
DO \$\$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = '${READONLY_USER}') THEN
    EXECUTE format('CREATE ROLE %I LOGIN PASSWORD %L', '${READONLY_USER}', '${READONLY_PASSWORD}');
  END IF;
END
\$\$;
GRANT CONNECT ON DATABASE "${POSTGRES_DB}" TO "${READONLY_USER}";
GRANT USAGE ON SCHEMA public TO "${READONLY_USER}";
GRANT SELECT ON ALL TABLES IN SCHEMA public TO "${READONLY_USER}";
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO "${READONLY_USER}";
SQL
else
  echo "READONLY_USER/READONLY_PASSWORD не задані — роль лише для читання пропущено" >&2
fi
