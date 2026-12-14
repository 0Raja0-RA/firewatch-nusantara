#!/usr/bin/env bash
# Menyimpan FIRMS MAP_KEY dan membuat GFW API key ke ~/firewatch-nusantara/.env
# Nilai key dan password tidak pernah ditampilkan.
set -uo pipefail

mkdir -p ~/firewatch-nusantara && cd ~/firewatch-nusantara || exit 1
umask 077
touch .env && chmod 600 .env
GFW=https://data-api.globalforestwatch.org

# 1. FIRMS MAP_KEY
if ! grep -q '^FIRMS_MAP_KEY=.' .env; then
  read -rsp "FIRMS MAP_KEY: " K; echo
  [ -n "$K" ] && echo "FIRMS_MAP_KEY=$K" >> .env
  unset K
fi

# 2. GFW API key
if ! grep -q '^GFW_API_KEY=.' .env; then
  read -rp "Email GFW: " GFW_EMAIL
  read -rsp "Password GFW: " GFW_PASSWORD; echo
  TOKEN=$(curl -s -m 60 -X POST "$GFW/auth/token" \
    --data-urlencode "username=$GFW_EMAIL" \
    --data-urlencode "password=$GFW_PASSWORD" |
    python3 -c 'import sys,json
try:
    d = json.load(sys.stdin); print(d.get("data", d)["access_token"])
except Exception:
    print("Login gagal:", d if "d" in dir() else "respons tidak terbaca", file=sys.stderr)')
  unset GFW_PASSWORD
  if [ -z "$TOKEN" ]; then
    echo "Token GFW GAGAL. Cek email/password."; exit 1
  fi
  echo "Token GFW OK"

  BODY=$(python3 -c 'import json,sys; print(json.dumps({"alias":"firewatch-nusantara","organization":"Tugas Akhir Data Processing Workflow","email":sys.argv[1],"domains":[]}))' "$GFW_EMAIL")
  curl -s -m 60 -X POST "$GFW/auth/apikey" \
    -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d "$BODY" |
    python3 -c 'import sys,json
d = json.load(sys.stdin)
k = d.get("data", d)
if "api_key" in k:
    print("GFW_API_KEY=" + k["api_key"])
    print("# GFW key expires:", k.get("expires_on"))
else:
    print("Gagal membuat API key:", d, file=sys.stderr)' >> .env
  unset TOKEN
fi

# 3. Verifikasi (tanpa menampilkan key)
set -a; . ./.env; set +a
echo
echo "== Status FIRMS MAP_KEY"
curl -s -m 60 "https://firms.modaps.eosdis.nasa.gov/mapserver/mapkey_status/?MAP_KEY=${FIRMS_MAP_KEY:-}"; echo
echo "== Validasi GFW API key (query kecil dengan header x-api-key)"
SQL="SELECT COUNT(*) FROM results WHERE gfw_integrated_alerts__date = '2026-08-01'"
GEOM='{"type":"Polygon","coordinates":[[[110.3,-1.8],[110.4,-1.8],[110.4,-1.7],[110.3,-1.7],[110.3,-1.8]]]}'
curl -s -m 90 -L -w '  HTTP %{http_code}' -X POST "$GFW/dataset/gfw_integrated_alerts/latest/query/json" \
  -H "x-api-key: ${GFW_API_KEY:-none}" -H "Content-Type: application/json" \
  -d "{\"sql\":\"$SQL\",\"geometry\":$GEOM}"; echo
echo "== Isi .env (hanya nama variabel)"
grep -o '^[A-Z_]*=' .env
grep 'expires' .env
