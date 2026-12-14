-- Star schema Firewatch Nusantara.
-- Sumber: tabel sementara src_region, src_hotspot, src_alert (dibuat build_warehouse.py).

CREATE TABLE dim_region (
    region_key  INTEGER PRIMARY KEY,
    region_id   VARCHAR NOT NULL UNIQUE,  -- shapeID geoBoundaries
    region_name VARCHAR NOT NULL
);
INSERT INTO dim_region
SELECT row_number() OVER (ORDER BY region_id), region_id, region_name FROM src_region;

CREATE TABLE dim_date (
    date_key   INTEGER PRIMARY KEY,       -- YYYYMMDD
    full_date  DATE NOT NULL UNIQUE,
    year       INTEGER NOT NULL,
    month      INTEGER NOT NULL,
    day        INTEGER NOT NULL,
    iso_week   INTEGER NOT NULL,
    week_start DATE NOT NULL
);
INSERT INTO dim_date
SELECT CAST(strftime(d, '%Y%m%d') AS INTEGER), d, year(d), month(d), day(d), week(d),
       CAST(date_trunc('week', d) AS DATE)
FROM (
    SELECT CAST(unnest(generate_series(min(d), max(d), INTERVAL 1 DAY)) AS DATE) AS d
    FROM (SELECT acq_date AS d FROM src_hotspot UNION ALL SELECT alert_date FROM src_alert)
);

CREATE TABLE fact_hotspot (               -- grain: satu deteksi hotspot
    hotspot_id       BIGINT PRIMARY KEY,
    date_key         INTEGER NOT NULL REFERENCES dim_date (date_key),
    region_key       INTEGER NOT NULL REFERENCES dim_region (region_key),
    acq_datetime_utc TIMESTAMP NOT NULL,
    latitude         DOUBLE NOT NULL,
    longitude        DOUBLE NOT NULL,
    satellite        VARCHAR NOT NULL,
    confidence       VARCHAR NOT NULL,
    brightness_k     DOUBLE,
    frp_mw           DOUBLE,
    daynight         VARCHAR,
    source           VARCHAR
);
INSERT INTO fact_hotspot
SELECT row_number() OVER (ORDER BY h.acq_datetime_utc, h.latitude, h.longitude),
       CAST(strftime(h.acq_date, '%Y%m%d') AS INTEGER), r.region_key, h.acq_datetime_utc,
       h.latitude, h.longitude, h.satellite, h.confidence, h.bright_ti4, h.frp,
       h.daynight, h.source
FROM src_hotspot h JOIN dim_region r USING (region_id);

CREATE TABLE fact_forest_alert (          -- grain: wilayah x tanggal x confidence
    date_key    INTEGER NOT NULL REFERENCES dim_date (date_key),
    region_key  INTEGER NOT NULL REFERENCES dim_region (region_key),
    confidence  VARCHAR NOT NULL,
    pixel_count BIGINT NOT NULL,
    area_ha     DOUBLE NOT NULL,
    PRIMARY KEY (date_key, region_key, confidence)
);
INSERT INTO fact_forest_alert
SELECT CAST(strftime(a.alert_date, '%Y%m%d') AS INTEGER), r.region_key, a.confidence,
       a.pixel_count, a.area_ha
FROM src_alert a JOIN dim_region r USING (region_id);

-- Ringkasan mingguan per wilayah untuk analitik. Kedua fakta diagregasi terpisah
-- sebelum digabung agar baris tidak berlipat.
CREATE VIEW v_weekly_region AS
WITH h AS (
    SELECT region_key, week_start, count(*) AS hotspot_count, sum(frp_mw) AS frp_total_mw
    FROM fact_hotspot JOIN dim_date USING (date_key) GROUP BY ALL
),
a AS (
    SELECT region_key, week_start, sum(area_ha) AS alert_area_ha
    FROM fact_forest_alert JOIN dim_date USING (date_key) GROUP BY ALL
)
SELECT r.region_name, region_key, week_start,
       coalesce(h.hotspot_count, 0) AS hotspot_count, h.frp_total_mw, a.alert_area_ha
FROM h FULL JOIN a USING (region_key, week_start)
JOIN dim_region r USING (region_key);
