#!/bin/sh
set -e
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -c 'import aiohttp,telethon,qrcode,PIL,tzdata,tomllib' 2>/dev/null || .venv/bin/python -m pip install -r requirements.txt
exec .venv/bin/python checkin.py web
