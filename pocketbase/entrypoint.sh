#!/bin/sh
set -eu

PB="/pb/pocketbase"
FLAGS="--dir=/pb/pb_data --migrationsDir=/pb/pb_migrations"

# Create or update the admin (superuser) account for the dashboard at /_/
if [ -n "${PB_ADMIN_EMAIL:-}" ] && [ -n "${PB_ADMIN_PASSWORD:-}" ]; then
  # shellcheck disable=SC2086
  $PB superuser upsert "$PB_ADMIN_EMAIL" "$PB_ADMIN_PASSWORD" $FLAGS
fi

# shellcheck disable=SC2086
exec $PB serve --http=0.0.0.0:8090 $FLAGS
