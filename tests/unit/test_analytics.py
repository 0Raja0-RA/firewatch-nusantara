import pandas as pd
import pytest

pytest.importorskip("pandas")

from src.analytics.features import add_features, anomaly_score, weekly_panel  # noqa: E402


def panel_contoh():
    weekly = pd.DataFrame({
        "region_key": [1, 1],
        "week_start": pd.to_datetime(["2025-08-04", "2026-08-03"]),
        "hotspot_count": [10, 90],
        "alert_area_ha": [1.0, 2.0],
    })
    return weekly_panel(weekly, [1], "2025-01-06", "2026-08-10")


def test_minggu_tanpa_deteksi_diisi_nol():
    panel = panel_contoh()
    assert panel["hotspot_count"].sum() == 100
    assert panel["hotspot_count"].isna().sum() == 0


def test_fitur_tidak_memakai_data_masa_depan():
    panel = panel_contoh()
    cutoff = pd.Timestamp("2026-08-03")
    changed = panel.copy()
    changed.loc[changed["week_start"] >= cutoff, ["hotspot_count", "alert_area_ha"]] = 9999
    cols = ["lag_1", "lag_4", "alert_lag_1", "mean_4", "lag_52", "clim_mean"]
    before, after = add_features(panel), add_features(changed)
    row = before["week_start"] == cutoff
    pd.testing.assert_frame_equal(before.loc[row, cols], after.loc[row, cols])


def test_lonjakan_dibanding_tahun_sebelumnya_berskor_tinggi():
    df = add_features(panel_contoh())
    row = df[df["week_start"] == pd.Timestamp("2026-08-03")]
    assert anomaly_score(row).iloc[0] > 3
