"""Query verifikasi tabel analitik. Jalankan: python -m scripts.check_warehouse"""

import duckdb

QUERIES = {
    "Contoh fact_hotspot + dimensi": """
        SELECT d.full_date, r.region_name, f.confidence, f.frp_mw, f.satellite
        FROM fact_hotspot f JOIN dim_date d USING (date_key)
        JOIN dim_region r USING (region_key)
        ORDER BY f.frp_mw DESC LIMIT 5""",
    "Alert deforestasi per wilayah": """
        SELECT r.region_name, sum(f.pixel_count) AS piksel, round(sum(f.area_ha), 1) AS ha
        FROM fact_forest_alert f JOIN dim_region r USING (region_key)
        GROUP BY ALL ORDER BY ha DESC LIMIT 5""",
    "Ringkasan mingguan (v_weekly_region)": """
        SELECT region_name, week_start, hotspot_count,
               round(alert_area_ha, 1) AS alert_ha
        FROM v_weekly_region ORDER BY hotspot_count DESC LIMIT 5""",
}

con = duckdb.connect("data/warehouse/firewatch.duckdb", read_only=True)
for title, query in QUERIES.items():
    print(f"\n== {title}")
    con.sql(query).show()
