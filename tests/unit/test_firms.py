from datetime import date

from src.ingestion import firms


def test_jendela_maksimal_lima_hari_tanpa_celah():
    result = list(firms.windows(date(2026, 8, 1), date(2026, 8, 12), date(2026, 8, 31)))
    assert [(d, n) for _, d, n in result] == [
        (date(2026, 8, 1), 5), (date(2026, 8, 6), 5), (date(2026, 8, 11), 2),
    ]


def test_sp_dan_nrt_tidak_dicampur():
    result = list(firms.windows(date(2026, 8, 30), date(2026, 9, 2), date(2026, 8, 31)))
    assert result == [
        (firms.SP, date(2026, 8, 30), 2), (firms.NRT, date(2026, 9, 1), 2),
    ]


def test_watermark_disimpan_dan_dibaca(tmp_path, monkeypatch):
    monkeypatch.setattr(firms, "STATE_FILE", tmp_path / "wm.json")
    assert firms.read_watermark() is None
    firms.write_watermark(date(2026, 8, 29))
    assert firms.read_watermark() == date(2026, 8, 29)
