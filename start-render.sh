#!/bin/sh
set -eu

python manage.py migrate --noinput
python manage.py bootstrap_render_catalog
python manage.py reset_admin --create-only
exec gunicorn core.wsgi:application --bind "0.0.0.0:${PORT:-10000}" --threads "${GUNICORN_THREADS:-4}" --access-logfile -
