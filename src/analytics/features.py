"""Panel mingguan per kabupaten, fitur forecasting, dan skor anomali.

Aturan anti data leakage: semua fitur untuk minggu t hanya memakai data sampai minggu t-1,
dan baseline musiman hanya memakai tahun-tahun sebelumnya.
"""

import numpy as np
import pandas as pd

LAGS = (1, 2, 3, 4)


def weekly_panel(weekly, regions, start, end):
    """Lengkapi kombinasi wilayah x minggu; minggu tanpa deteksi bernilai 0."""
    weeks = pd.date_range(start, end, freq="W-MON")
    index = pd.MultiIndex.from_product([regions, weeks], names=["region_key", "week_start"])
    panel = weekly.set_index(["region_key", "week_start"]).reindex(index)
    panel = panel[["hotspot_count", "alert_area_ha"]].fillna(0).reset_index()
    iso = panel["week_start"].dt.isocalendar()
    panel["year"] = iso["year"].astype(int)
    panel["week"] = iso["week"].astype(int)
    return panel


def climatology(panel, window=2):
    """Rata-rata dan variansi minggu yang sama (+/- window) pada tahun-tahun SEBELUMNYA."""
    out = []
    for year in sorted(panel["year"].unique()):
        current = panel.loc[panel["year"] == year, ["region_key", "week_start", "week"]]
        past = panel.loc[panel["year"] < year, ["region_key", "week", "hotspot_count"]]
        if past.empty:
            out.append(current.assign(clim_mean=np.nan, clim_var=np.nan))
            continue
        shifted = pd.concat(
            past.assign(week=(past["week"] - 1 + d) % 52 + 1)
            for d in range(-window, window + 1)
        )
        stats = shifted.groupby(["region_key", "week"])["hotspot_count"].agg(
            clim_mean="mean", clim_var="var"
        )
        out.append(current.join(stats, on=["region_key", "week"]))
    cols = ["region_key", "week_start", "clim_mean", "clim_var"]
    return panel.merge(pd.concat(out)[cols], on=["region_key", "week_start"], how="left")


def add_features(panel):
    """Fitur untuk memprediksi hotspot_count minggu t."""
    df = climatology(panel).sort_values(["region_key", "week_start"]).reset_index(drop=True)
    group = df.groupby("region_key")
    for lag in LAGS:
        df[f"lag_{lag}"] = group["hotspot_count"].shift(lag)
        df[f"alert_lag_{lag}"] = group["alert_area_ha"].shift(lag)
    df["mean_4"] = df[[f"lag_{lag}" for lag in LAGS]].mean(axis=1)
    df["lag_52"] = group["hotspot_count"].shift(52)
    df["week_sin"] = np.sin(2 * np.pi * df["week"] / 52)
    df["week_cos"] = np.cos(2 * np.pi * df["week"] / 52)
    return df


FEATURES = (
    [f"lag_{lag}" for lag in LAGS]
    + [f"alert_lag_{lag}" for lag in LAGS]
    + ["mean_4", "lag_52", "clim_mean", "week_sin", "week_cos"]
)


def anomaly_score(df):
    """Skor z terhadap baseline musiman. Penyebut ditambah mean+1 (sifat data hitungan)."""
    var = df["clim_var"].fillna(0) + df["clim_mean"] + 1
    return (df["hotspot_count"] - df["clim_mean"]) / np.sqrt(var)
