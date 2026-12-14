import pytest

from src.ingestion import http_client


class FakeConnection:
    """Pengganti HTTPSConnection: mengembalikan status sesuai urutan, tanpa jaringan."""

    statuses = []
    calls = 0

    def __init__(self, netloc, timeout):
        pass

    def request(self, method, path, body=None, headers=None):
        FakeConnection.calls += 1

    def getresponse(self):
        self.status = FakeConnection.statuses.pop(0)
        return self

    def read(self):
        return b"isi"

    def getheader(self, name):
        return None

    def close(self):
        pass


@pytest.fixture
def delays(monkeypatch):
    """Catat jeda retry tanpa benar-benar menunggu."""
    waited = []
    FakeConnection.calls = 0
    monkeypatch.setattr(http_client.http.client, "HTTPSConnection", FakeConnection)
    monkeypatch.setattr(http_client.time, "sleep", waited.append)
    return waited


def test_retry_dengan_backoff_eksponensial(delays):
    FakeConnection.statuses = [500, 429, 200]
    assert http_client.fetch("https://contoh.test/a") == b"isi"
    assert delays == [2, 4]


def test_berhenti_setelah_empat_percobaan(delays):
    FakeConnection.statuses = [503] * 4
    with pytest.raises(http_client.FetchError):
        http_client.fetch("https://contoh.test/a")
    assert FakeConnection.calls == 4
    assert delays == [2, 4, 8]


def test_error_klien_tidak_diulang(delays):
    FakeConnection.statuses = [403]
    with pytest.raises(http_client.FetchError, match="HTTP 403"):
        http_client.fetch("https://contoh.test/a")
    assert FakeConnection.calls == 1
    assert delays == []
