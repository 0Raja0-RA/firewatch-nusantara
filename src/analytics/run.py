"""Analisis utama: EDA, hubungan alert-hotspot, forecasting, dan deteksi anomali.

Jalankan:  python -m src.analytics.run
Hasil (grafik PNG dan tabel CSV) ditulis ke docs/analytics/.
"""

import json
from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, root_mean_squared_error

from src.analytics.features import FEATURES, add_features, anomaly_score, weekly_panel

DB = Path("data/warehouse/firewatch.duckdb")
OUT = Path("docs/analytics")
TEST_YEAR = 2026
BLUE, ORANGE, INK, GRID = "#2a78d6", "#eb6834", "#333333", "#e5e5e5"


def load():
    con = duckdb.connect(str(DB), read_only=True)
    weekly = con.execute(
        "SELECT region_key, week_start, hotspot_count, coalesce(alert_area_ha, 0) AS alert_area_ha "
        "FROM v_weekly_region"
    ).df()
    regions = con.execute("SELECT region_key, region_name FROM dim_region ORDER BY 1").df()
    first, last = con.execute(
        "SELECT min(d.full_date), max(d.full_date) FROM fact_hotspot f JOIN dim_date d "
        "USING (date_key)"
    ).fetchone()
    con.close()
    weekly["week_start"] = pd.to_datetime(weekly["week_start"])
    # hanya minggu yang lengkap (Senin sampai Minggu)
    start = pd.Timestamp(first) + pd.Timedelta(days=(7 - pd.Timestamp(first).weekday()) % 7)
    end = pd.Timestamp(last) - pd.Timedelta(days=6)
    return weekly_panel(weekly, regions["region_key"], start, end), regions


def chart(name, title, ylabel="", size=(10, 4.2)):
    fig, ax = plt.subplots(figsize=size, dpi=160)
    ax.set_title(title, loc="left", color=INK, fontsize=12, fontweight="bold")
    ax.set_ylabel(ylabel, color=INK)
    ax.spines[["top", "right"]].set_visible(False)
    ax.tick_params(colors=INK, labelsize=8)
    ax.set_axisbelow(True)

    def save():
        fig.tight_layout()
        fig.savefig(OUT / f"{name}.png")
        plt.close(fig)

    return ax, save


def eda(panel, names):
    national = panel.groupby("week_start")["hotspot_count"].sum()
    ax, save = chart("01_tren_mingguan", "Hotspot per minggu, seluruh Indonesia", "hotspot")
    ax.plot(national.index, national.values, color=BLUE, linewidth=1.8)
    peak = national.idxmax()
    ax.annotate(f"puncak {int(national.max()):,}\n{peak:%d %b %Y}", (peak, national.max()),
                xytext=(8, -20), textcoords="offset points", fontsize=8, color=INK)
    ax.grid(axis="y", color=GRID)
    save()

    total = panel.groupby("region_key")["hotspot_count"].sum()
    top = total.nlargest(10).sort_values()
    ax, save = chart("02_top_kabupaten", "10 kabupaten/kota dengan hotspot terbanyak",
                     size=(9, 4.5))
    bars = ax.barh([names[k] for k in top.index], top.values, color=BLUE, height=0.65)
    ax.bar_label(bars, labels=[f"{int(v):,}" for v in top.values], padding=3, fontsize=8)
    ax.grid(axis="x", color=GRID)
    ax.margins(x=0.1)
    save()
    return {
        "total_hotspot": int(panel["hotspot_count"].sum()),
        "per_tahun": panel.groupby("year")["hotspot_count"].sum().astype(int).to_dict(),
        "puncak_minggu": str(peak.date()),
        "puncak_jumlah": int(national.max()),
        "top_kabupaten": {names[k]: int(v) for k, v in top[::-1].items()},
        "porsi_top10": round(float(top.sum() / total.sum()), 3),
    }


def lag_analysis(df):
    """Korelasi alert minggu t-lag dengan hotspot minggu t.

    Lag negatif (alert SETELAH hotspot) dipakai sebagai pembanding: bila nilainya sama
    tinggi, hubungan tersebut bukan sinyal peringatan dini.
    """
    value = np.log1p(df["hotspot_count"])
    alert = np.log1p(df["alert_area_ha"])
    keys = [df["region_key"], df["week"]]
    anomaly_h = value - value.groupby(keys).transform("mean")
    anomaly_a = alert - alert.groupby(keys).transform("mean")
    lags = list(range(-4, 9))
    raw, adjusted = [], []
    for lag in lags:
        raw.append(value.corr(alert.groupby(df["region_key"]).shift(lag)))
        adjusted.append(anomaly_h.corr(anomaly_a.groupby(df["region_key"]).shift(lag)))
    table = pd.DataFrame({"lag_minggu": lags, "korelasi_mentah": raw,
                          "korelasi_setelah_musim_dibuang": adjusted})
    table.to_csv(OUT / "korelasi_lag.csv", index=False)

    ax, save = chart("03_korelasi_lag", "Korelasi alert deforestasi dengan hotspot per jeda minggu",
                     "korelasi Pearson")
    x = np.array(lags)
    ax.bar(x - 0.2, raw, width=0.38, color=BLUE, label="mentah")
    ax.bar(x + 0.2, adjusted, width=0.38, color=ORANGE, label="setelah pola musim dibuang")
    ax.axvline(-0.5, color="#999999", linewidth=0.8, linestyle="--")
    ax.set_xlabel("alert terjadi n minggu sebelum hotspot (negatif = sesudah)", color=INK)
    ax.set_xticks(x)
    ax.grid(axis="y", color=GRID)
    ax.legend(frameon=False, fontsize=8)
    save()
    return table.round(4).to_dict("records")


def inputs(df, features):
    """Data hitungan sangat timpang, jadi fitur jumlah dipakai dalam skala log."""
    x = df[features].copy()
    counts = [c for c in features if c.startswith(("lag_", "alert_lag_", "mean_", "clim_"))]
    x[counts] = np.log1p(x[counts])
    return x


def fit_predict(kind, train, data, features=FEATURES):
    """kind: poisson, log (target log1p), atau delta (perubahan terhadap minggu lalu)."""
    params = {"learning_rate": 0.05, "max_iter": 300, "random_state": 42,
              "min_samples_leaf": 100}
    target = train["hotspot_count"]
    if kind == "poisson":
        model = HistGradientBoostingRegressor(loss="poisson", **params)
        return model.fit(train[features], target).predict(data[features])
    model = HistGradientBoostingRegressor(loss="absolute_error", **params)
    base_train, base_data = 0, 0
    if kind == "delta":
        base_train, base_data = np.log1p(train["lag_1"]), np.log1p(data["lag_1"])
    model.fit(inputs(train, features), np.log1p(target) - base_train)
    return np.clip(np.expm1(model.predict(inputs(data, features)) + base_data), 0, None)


MODELS = {
    "Gradient boosting, loss Poisson": "poisson",
    "Gradient boosting, skala log": "log",
    "Gradient boosting, selisih minggu lalu": "delta",
}
NO_ALERT = [f for f in FEATURES if not f.startswith("alert_")]


def forecast(df, names):
    """Walk-forward: tiap tahun uji hanya dilatih dengan tahun-tahun sebelumnya.

    Model dipilih dari tahun validasi (TEST_YEAR - 1); TEST_YEAR tidak ikut memilih.
    """
    usable = df.dropna(subset=["lag_4"])
    valid_year = TEST_YEAR - 1
    splits = {
        "validasi": (usable[usable["year"] < valid_year], usable[usable["year"] == valid_year]),
        "uji": (usable[usable["year"] < TEST_YEAR], usable[usable["year"] >= TEST_YEAR]),
    }
    rows, preds = {}, {}

    def score(name, split, actual, pred):
        row = rows.setdefault(name, {"model": name})
        row[f"MAE_{split}"] = round(float(mean_absolute_error(actual, pred)), 3)
        row[f"RMSE_{split}"] = round(float(root_mean_squared_error(actual, pred)), 3)

    for split, (train, test) in splits.items():
        actual = test["hotspot_count"]
        score("Baseline: sama dengan minggu lalu", split, actual, test["lag_1"])
        score("Baseline: rata-rata musiman", split, actual, test["clim_mean"].fillna(0))
        for name, kind in MODELS.items():
            preds[name, split] = fit_predict(kind, train, test)
            score(name, split, actual, preds[name, split])

    chosen = min(MODELS, key=lambda name: rows[name]["MAE_validasi"])
    for split, (train, test) in splits.items():
        pred = fit_predict(MODELS[chosen], train, test, NO_ALERT)
        score("Model terpilih tanpa fitur alert", split, test["hotspot_count"], pred)
    table = list(rows.values())
    pd.DataFrame(table).to_csv(OUT / "evaluasi.csv", index=False)

    shown = pd.concat(
        test.assign(pred=preds[chosen, split]) for split, (_, test) in splits.items()
    ).groupby("week_start")[["hotspot_count", "pred"]].sum()
    ax, save = chart("04_forecast_vs_aktual",
                     f"Prediksi satu minggu ke depan, {TEST_YEAR - 1} dan {TEST_YEAR} (nasional)",
                     "hotspot")
    ax.plot(shown.index, shown["hotspot_count"], color=BLUE, linewidth=1.8, label="aktual")
    ax.plot(shown.index, shown["pred"], color=ORANGE, linewidth=1.8, label="prediksi")
    ax.axvline(pd.Timestamp(f"{TEST_YEAR}-01-01"), color="#999999", linewidth=0.8, linestyle="--")
    ax.grid(axis="y", color=GRID)
    ax.legend(frameon=False, fontsize=8)
    save()
    return {"model_terpilih": chosen, "evaluasi": table,
            "baris_latih": len(splits["uji"][0]), "baris_uji": len(splits["uji"][1])}


def next_week(panel, names, chosen):
    """Latih dengan seluruh data lalu prediksi minggu setelah minggu lengkap terakhir."""
    target = panel["week_start"].max() + pd.Timedelta(weeks=1)
    iso = target.isocalendar()
    future = pd.DataFrame({"region_key": panel["region_key"].unique(), "week_start": target,
                           "hotspot_count": np.nan, "alert_area_ha": np.nan,
                           "year": iso[0], "week": iso[1]})
    df = add_features(pd.concat([panel, future], ignore_index=True))
    train = df[df["week_start"] < target].dropna(subset=["lag_4"])
    ahead = df[df["week_start"] == target]
    result = pd.DataFrame({"kabupaten": ahead["region_key"].map(names),
                           "prediksi": fit_predict(MODELS[chosen], train, ahead).round(1),
                           "minggu_terakhir": ahead["lag_1"].astype(int)})
    result = result.nlargest(10, "prediksi")
    result.to_csv(OUT / "prediksi_minggu_depan.csv", index=False)
    return {"minggu": str(target.date()), "teratas": result.to_dict("records")}


def anomalies(df, names):
    recent = df[(df["year"] >= TEST_YEAR) & df["clim_mean"].notna()].copy()
    recent["skor"] = anomaly_score(recent)
    flagged = recent[(recent["skor"] >= 3) & (recent["hotspot_count"] >= 20)]
    table = pd.DataFrame({
        "kabupaten": flagged["region_key"].map(names),
        "minggu": flagged["week_start"].dt.date,
        "hotspot": flagged["hotspot_count"].astype(int),
        "baseline": flagged["clim_mean"].round(1),
        "selisih": (flagged["hotspot_count"] - flagged["clim_mean"]).round(0).astype(int),
        "skor": flagged["skor"].round(1),
    }).sort_values("selisih", ascending=False)  # prioritas: kelebihan terbesar
    table.to_csv(OUT / "anomali.csv", index=False)

    top = table.drop_duplicates("kabupaten").head(10)[::-1]
    ax, save = chart("05_anomali", f"Lonjakan tidak wajar {TEST_YEAR}: hotspot vs baseline musiman",
                     size=(10, 5))
    labels = [f"{r.kabupaten} ({r.minggu:%d %b})" for r in top.itertuples()]
    y = np.arange(len(top))
    for offset, column, color, label in [(0.2, "hotspot", ORANGE, "minggu anomali"),
                                         (-0.2, "baseline", BLUE, "baseline tahun sebelumnya")]:
        bars = ax.barh(y + offset, top[column], height=0.38, color=color, label=label)
        ax.bar_label(bars, labels=[f"{v:,.0f}" for v in top[column]], padding=3, fontsize=7)
    ax.margins(x=0.1)
    ax.set_yticks(y, labels)
    ax.grid(axis="x", color=GRID)
    ax.legend(frameon=False, fontsize=8)
    save()
    return {"jumlah_anomali": len(table), "kabupaten_terdampak": int(table["kabupaten"].nunique()),
            "teratas": table.head(10).astype({"minggu": str}).to_dict("records")}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    panel, regions = load()
    names = dict(zip(regions["region_key"], regions["region_name"]))
    df = add_features(panel)
    result = forecast(df, names)
    summary = {
        "periode": [str(panel["week_start"].min().date()), str(panel["week_start"].max().date())],
        "eda": eda(panel, names),
        "korelasi_lag": lag_analysis(df),
        "forecast": result,
        "minggu_depan": next_week(panel, names, result["model_terpilih"]),
        "anomali": anomalies(df, names),
    }
    (OUT / "ringkasan.json").write_text(json.dumps(summary, indent=2, default=int))
    print(f"Periode: {summary['periode'][0]} s.d. {summary['periode'][1]}")
    print(f"Total hotspot: {summary['eda']['total_hotspot']:,}")
    print(pd.DataFrame(result["evaluasi"]).to_string(index=False))
    print(f"Model terpilih (dari validasi {TEST_YEAR - 1}): {result['model_terpilih']}")
    print(f"Anomali {TEST_YEAR}: {summary['anomali']['jumlah_anomali']} minggu-kabupaten")
    print(f"Grafik dan tabel: {OUT}/")


if __name__ == "__main__":
    main()
