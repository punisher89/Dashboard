#!/bin/sh
set -eu
cd /DATA/AppData/sonarr-russian-proxy
[ -f .env ] || { echo 'Missing .env'; exit 1; }
mkdir -p data
chown 65534:65534 data
chmod 600 .env
if ! grep -q '^TMDB_PROXY=' .env; then printf '\nTMDB_PROXY=http://192.168.1.94:9000\n' >> .env; fi
docker compose up -d --build --force-recreate
