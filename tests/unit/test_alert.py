from src.monitoring import alert


def test_format_pesan_discord_dan_slack():
    assert alert.payload("https://discord.com/api/webhooks/x", "halo") == {"content": "halo"}
    assert alert.payload("https://hooks.slack.com/services/x", "halo") == {"text": "halo"}


def test_secret_disamarkan(monkeypatch):
    monkeypatch.setenv("GFW_API_KEY", "rahasia123")
    assert alert.redact("gagal dengan rahasia123") == "gagal dengan <GFW_API_KEY>"


def test_webhook_gagal_tidak_melempar_error_dan_tetap_tercatat(tmp_path, monkeypatch):
    monkeypatch.setenv("FIREWATCH_DIR", str(tmp_path))
    monkeypatch.setenv("ALERT_WEBHOOK_URL", "bukan-url")
    assert alert.notify("task gagal") is False
    assert "task gagal" in (tmp_path / "data/monitoring/alerts.log").read_text(encoding="utf-8")
