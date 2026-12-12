#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
mkdir -p public/static public/media private_uploads logs tmp
chmod 700 private_uploads
python manage.py check
python manage.py migrate --noinput
python manage.py collectstatic --noinput
touch tmp/restart.txt
printf '\nTatami Plus prepared. Passenger serves public/; keep private_uploads/ outside it.\n'
