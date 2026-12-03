from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from web_log_reports.main import create_app

LINE = '127.0.0.1 - - [12/Nov/2026:10:00:00 +0400] "GET / HTTP/1.1" 200 123'


@pytest.fixture
def client():
    with TestClient(create_app()) as instance:
        yield instance


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_ingest_and_analyze(client):
    response = client.post("/logs", json={"lines": [LINE, LINE.replace("200 123", "500 10")]})
    assert response.status_code == 201
    assert response.json() == {"accepted": 2}
    assert client.get("/stats").json() == {
        "requests": 2,
        "errors": 1,
        "error_rate_percent": 50.0,
        "bytes_sent": 133,
    }


def test_invalid_batch_is_atomic(client):
    response = client.post("/logs", json={"lines": [LINE, "broken"]})
    assert response.status_code == 400
    assert client.get("/stats").json()["requests"] == 0


def test_download_pdf_after_ingesting_sample_log(client):
    fixture = Path(__file__).parents[1] / "fixtures" / "lab6_access.log"
    lines = fixture.read_text(encoding="utf-8").splitlines()
    assert client.post("/logs", json={"lines": lines}).json() == {"accepted": 5}
    assert client.get("/stats").json() == {
        "requests": 5,
        "errors": 2,
        "error_rate_percent": 40.0,
        "bytes_sent": 2600,
    }

    response = client.get("/report.pdf")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == 'attachment; filename="access-report.pdf"'
    assert response.content.startswith(b"%PDF-")


def test_demo_source_can_be_filtered_by_inclusive_period():
    fixture = Path(__file__).parents[1] / "fixtures" / "lab6_access.log"
    with TestClient(create_app(fixture)) as client:
        assert client.get("/log-period").json() == {
            "start": "2026-11-25T10:00:00+04:00",
            "end": "2026-11-25T10:00:20+04:00",
        }
        period = {"start": "2026-11-25T06:00:05Z", "end": "2026-11-25T10:00:15+04:00"}
        response = client.get("/stats", params=period)
        assert response.status_code == 200
        assert response.json() == {
            "requests": 3,
            "errors": 1,
            "error_rate_percent": 33.33,
            "bytes_sent": 1400,
        }
        pdf = client.get("/report.pdf", params=period)
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
        assert client.get("/stats").json()["requests"] == 5


def test_report_rejects_reversed_period(client):
    period = {"start": "2026-11-25T10:00:15+04:00", "end": "2026-11-25T10:00:05+04:00"}
    assert client.get("/stats", params=period).status_code == 400
    assert client.get("/report.pdf", params=period).status_code == 400


def test_fluent_bit_records_persist_and_retries_do_not_duplicate_them(tmp_path):
    database = tmp_path / "logs.sqlite3"
    headers = {"X-Log-Source": "test-nginx"}
    record = {"file": "/var/log/nginx/access.log", "offset": 0, "log": LINE}
    batch = [record, {**record, "offset": 82}, {**record, "offset": 164, "log": "broken"}]

    with TestClient(create_app(database=database)) as client:
        response = client.post("/logs/fluent-bit", json=batch, headers=headers)
        assert response.status_code == 201
        assert response.json() == {"accepted": 2, "duplicates": 0, "rejected": 1}

    with TestClient(create_app(database=database)) as client:
        assert client.get("/stats").json()["requests"] == 2
        response = client.post("/logs/fluent-bit", json=batch, headers=headers)
        assert response.json() == {"accepted": 0, "duplicates": 2, "rejected": 1}
        assert client.get("/stats").json()["requests"] == 2


@pytest.mark.parametrize("payload", [{"lines": []}, {"lines": [1]}, {}])
def test_request_validation(client, payload):
    assert client.post("/logs", json=payload).status_code == 422
