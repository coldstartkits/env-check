#!/bin/sh
# A small project whose .env.example has drifted in both directions.
# Nothing outside a temp directory is touched.
set -u

here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work" || exit 1
mkdir -p src

cat > .env.example <<'ENV'
# Where the app listens
PORT=8000

# Postgres
DATABASE_URL=postgres://localhost/app

# Nothing has read this since the old billing service
STRIPE_WEBHOOK_SECRET=
ENV

cat > src/db.py <<'PY'
import os

def connect():
    return os.environ["DATABASE_URL"]
PY

cat > src/cache.py <<'PY'
import os

def client():
    url = os.getenv("REDIS_URL", "redis://localhost:6379")
    ttl = os.getenv("CACHE_TTL_SECONDS", "60")
    return url, ttl
PY

cat > src/app.py <<'PY'
import os
from db import connect
from cache import client

port = int(os.environ.get("PORT", "8000"))
PY

mkdir -p web
cat > web/app.js <<'JS'
const token = process.env.SENTRY_DSN;
JS

echo "One .env.example, five variables read by the code, and three of them are not in it:"
echo
python3 "$here/env_check.py"
status=$?
echo
echo "Exit code $status means the two lists disagree. Nothing was changed;"
echo "the check only reads."
exit 0
