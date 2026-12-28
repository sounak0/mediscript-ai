#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
umask 077
[ -f .env ] || cp .env.example .env
chmod 600 .env
for key in POSTGRES_PASSWORD JWT_SECRET DEMO_PASSWORD; do
  if ! grep -q "^$key=." .env; then
    value=$(openssl rand -hex 32)
    printf '\n%s=%s\n' "$key" "$value" >> .env
  fi
done
