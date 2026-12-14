"""Smoke test: hotspot NASA FIRMS dan alert Global Forest Watch untuk satu kabupaten.

Jalankan dari root proyek (berisi .env):  python3 scripts/smoke_test.py
Hanya memakai pustaka standar. API key tidak pernah ditampilkan.
"""

import csv
import http.client
import io
import json
import sys
import time
import urllib.parse
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

KABUPATEN = "Ketapang"  # Kalimantan Barat
HOTSPOT_START, HOTSPOT_END = date(2026, 8, 23), date(2026, 8, 29)
ALERT_START, ALERT_END = date(2026, 8, 1), date(2026, 8, 29)
# SP = arsip final (s.d. 31 Agu 2026); NRT hanya memuat data sesudahnya
SOURCE = "VIIRS_SNPP_SP"

FIRMS = "https://firms.modaps.eosdis.nasa.gov/api"
GFW = "https://data-api.globalforestwatch.org"
BOUNDARY_META = "https://www.geoboundaries.org/api/current/gbOpen/IDN/ADM2/"
OUT = Path("data/smoke")


def load_env(path=Path(".env")):
    env = {}
    for line in path.read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip()
    return env


def fetch(url, data=None, headers=None, tries=3, redirects=3):
    """GET/POST dengan timeout, redirect, dan retry (backoff eksponensial).

    Memakai http.client karena GFW hanya menerima header 'x-api-key' huruf kecil,
    sedangkan urllib mengubahnya menjadi 'X-api-key' (ditolak dengan HTTP 403).
    """
    parts = urllib.parse.urlsplit(url)
    path = parts.path + (f"?{parts.query}" if parts.query else "")
    headers = {"User-Agent": "firewatch-nusantara", **(headers or {})}
    for attempt in range(1, tries + 1):
        try:
            conn = http.client.HTTPSConnection(parts.netloc, timeout=120)
            conn.request("POST" if data else "GET", path, body=data, headers=headers)
            resp = conn.getresponse()
            status, location, body = resp.status, resp.getheader("Location"), resp.read()
            conn.close()
        except (OSError, http.client.HTTPException) as err:
            reason = str(err)
        else:
            if status == 200:
                return status, body
            if status in (301, 302, 307, 308) and redirects:
                target = urllib.parse.urljoin(url, location)
                if urllib.parse.urlsplit(target).netloc != parts.netloc:
                    headers.pop("x-api-key", None)  # jangan bocorkan key ke host lain
                return fetch(target, data, headers, tries, redirects - 1)
            if status < 500 and status != 429:
                sys.exit(f"HTTP {status}: {body.decode(errors='replace')[:300]}")
            reason = f"HTTP {status}"
        if attempt == tries:
            sys.exit(f"Gagal setelah {tries} percobaan: {reason}")
        print(f"  percobaan {attempt} gagal ({reason}), ulangi...")
        time.sleep(2**attempt)


def polygons(geometry):
    if geometry["type"] == "Polygon":
        return [geometry["coordinates"]]
    return geometry["coordinates"]


def inside(lon, lat, ring):
    hit = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def in_region(lon, lat, geometry):
    return any(
        inside(lon, lat, p[0]) and not any(inside(lon, lat, h) for h in p[1:])
        for p in polygons(geometry)
    )


def main():
    env = load_env()
    OUT.mkdir(parents=True, exist_ok=True)

    print("=" * 62)
    print(f"SMOKE TEST  |  Kabupaten {KABUPATEN}, Kalimantan Barat")
    print("=" * 62)

    # 1. Batas wilayah
    meta = json.loads(fetch(BOUNDARY_META)[1])
    boundaries = json.loads(fetch(meta["simplifiedGeometryGeoJSON"])[1])
    matches = [
        f
        for f in boundaries["features"]
        if f["properties"]["shapeName"].strip().lower() == KABUPATEN.lower()
    ]
    if len(matches) != 1:
        sys.exit(f"Batas {KABUPATEN} ditemukan {len(matches)} kali")
    geometry = matches[0]["geometry"]
    points = [pt for p in polygons(geometry) for pt in p[0]]
    lons, lats = [p[0] for p in points], [p[1] for p in points]
    bbox = f"{min(lons):.3f},{min(lats):.3f},{max(lons):.3f},{max(lats):.3f}"
    print(f"\n[1] geoBoundaries ADM2: {len(boundaries['features'])} poligon")
    print(f"    bbox {KABUPATEN}: {bbox}")

    # 2. FIRMS: maksimum 5 hari per request, dibagi per jendela tanggal
    print(f"\n[2] NASA FIRMS {SOURCE}  {HOTSPOT_START} s.d. {HOTSPOT_END}")
    listing = fetch(f"{FIRMS}/data_availability/csv/{env['FIRMS_MAP_KEY']}/ALL")[1]
    for item in csv.DictReader(io.StringIO(listing.decode())):
        if item["data_id"] == SOURCE:
            print(f"    arsip tersedia: {item['min_date']} s.d. {item['max_date']}")
            if str(HOTSPOT_END) > item["max_date"]:
                sys.exit("Rentang tanggal di luar arsip sumber ini")
    rows, start = [], HOTSPOT_START
    while start <= HOTSPOT_END:
        days = min(5, (HOTSPOT_END - start).days + 1)
        url = f"{FIRMS}/area/csv/{env['FIRMS_MAP_KEY']}/{SOURCE}/{bbox}/{days}/{start}"
        status, body = fetch(url)
        text = body.decode()
        if not text.startswith("latitude"):
            sys.exit(f"Respons FIRMS tidak terduga: {text[:200]}")
        page = list(csv.DictReader(io.StringIO(text)))
        print(f"    jendela {start} ({days} hari): HTTP {status}, {len(page)} baris")
        rows += page
        start += timedelta(days=days)

    local = [
        r
        for r in rows
        if in_region(float(r["longitude"]), float(r["latitude"]), geometry)
    ]
    print(f"    total di bbox: {len(rows)} | di dalam {KABUPATEN}: {len(local)}")
    if local:
        print(f"    kolom: {', '.join(local[0])}")
        print(f"    confidence: {dict(Counter(r['confidence'] for r in local))}")
        print("    per hari:")
        for day, n in sorted(Counter(r["acq_date"] for r in local).items()):
            print(f"      {day}  {n:>5}")
        keys = [(r["latitude"], r["longitude"], r["acq_date"], r["acq_time"]) for r in local]
        print(f"    duplikat (lat, lon, tanggal, jam): {len(keys) - len(set(keys))}")
        frp = sorted(float(r["frp"]) for r in local)
        print(f"    FRP min/median/maks: {frp[0]} / {frp[len(frp) // 2]} / {frp[-1]} MW")
        with (OUT / "firms_hotspot.csv").open("w", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(local[0]))
            writer.writeheader()
            writer.writerows(local)

    # 3. GFW integrated alerts
    print(f"\n[3] GFW integrated alerts  {ALERT_START} s.d. {ALERT_END}")
    sql = (
        "SELECT gfw_integrated_alerts__date, gfw_integrated_alerts__confidence, "
        "COUNT(*), SUM(area__ha) AS area_ha FROM results "
        f"WHERE gfw_integrated_alerts__date >= '{ALERT_START}' "
        f"AND gfw_integrated_alerts__date <= '{ALERT_END}' "
        "GROUP BY gfw_integrated_alerts__date, gfw_integrated_alerts__confidence"
    )
    status, body = fetch(
        f"{GFW}/dataset/gfw_integrated_alerts/latest/query/json",
        data=json.dumps({"sql": sql, "geometry": geometry}).encode(),
        headers={"x-api-key": env["GFW_API_KEY"], "Content-Type": "application/json"},
    )
    alerts = json.loads(body)["data"]
    (OUT / "gfw_alerts.json").write_text(json.dumps(alerts, indent=2))
    print(f"    HTTP {status}, {len(alerts)} baris agregat (tanggal x confidence)")
    if alerts:
        print(f"    kolom: {', '.join(alerts[0])}")
        by_conf, by_week, area = Counter(), Counter(), 0.0
        for a in alerts:
            day = date.fromisoformat(a["gfw_integrated_alerts__date"])
            by_conf[a["gfw_integrated_alerts__confidence"]] += a["count"]
            by_week[(day - ALERT_START).days // 7 + 1] += a["count"]
            area += a["area_ha"] or 0
        print(f"    total alert (piksel): {sum(by_conf.values()):,}")
        print(f"    luas: {area:,.1f} ha")
        print(f"    confidence: {dict(by_conf)}")
        dates = sorted(a["gfw_integrated_alerts__date"] for a in alerts)
        print(f"    tanggal pertama/terakhir: {dates[0]} / {dates[-1]}")
        for week, n in sorted(by_week.items()):
            first = ALERT_START + timedelta(days=(week - 1) * 7)
            print(f"      minggu mulai {first}  {n:>8,}")

    print(f"\nData mentah disimpan di {OUT}/")


if __name__ == "__main__":
    main()
