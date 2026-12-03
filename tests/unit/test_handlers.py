from datetime import datetime
from unittest.mock import create_autospec, patch

import pytest
from fastapi.testclient import TestClient

from web_log_reports.main import create_app, log_store
from web_log_reports.parser import LogRecord
from web_log_reports.storage import SQLiteLogRepository

START = datetime.fromisoformat("2026-11-25T10:00:00+04:00")
END = datetime.fromisoformat("2026-11-25T10:01:00+04:00")
LINE = '192.0.2.10 - - [25/Nov/2026:10:00:00 +0400] "GET / HTTP/1.1" 200 120'
RECORD = LogRecord("192.0.2.10", START, "GET", "/", 200, 120)


@pytest.fixture
def store():
    return create_autospec(SQLiteLogRepository, instance=True, spec_set=True)


@pytest.fixture
def client(store):
    app = create_app()
    app.dependency_overrides[log_store] = lambda: store
    # TestClient only starts the database lifespan when used as a context manager.
    client = TestClient(app)
    try:
        yield client
    finally:
        client.close()


def test_invalid_batch_never_reaches_repository(client, store):
    response = client.post("/logs", json={"lines": [LINE, "invalid line"]})

    assert response.status_code == 400
    store.save.assert_not_called()


def test_fluent_bit_counts_rejected_and_duplicate_records_separately(client, store):
    store.save.return_value = 1
    source = {"file": "/var/log/nginx/access.log", "log": LINE}
    batch = [
        {**source, "offset": 0},
        {**source, "offset": 160},
        {**source, "offset": 320, "log": "invalid line"},
    ]

    response = client.post("/logs/fluent-bit", json=batch, headers={"X-Log-Source": "test-nginx"})

    assert response.status_code == 201
    assert response.json() == {"accepted": 1, "duplicates": 1, "rejected": 1}
    store.save.assert_called_once()
    [(first_record, first_key), (second_record, second_key)] = store.save.call_args.args[0]
    assert first_record == second_record == RECORD
    assert first_key and second_key and first_key != second_key


def test_pdf_endpoint_passes_period_and_summary_to_renderer(client, store):
    store.select.return_value = [RECORD]
    statistics = {"requests": 1, "errors": 0, "bytes_sent": 120, "error_rate_percent": 0.0}
    with (
        patch(
            "web_log_reports.main.summarize", autospec=True, return_value=statistics
        ) as summarize,
        patch("web_log_reports.main.render_pdf", autospec=True, return_value=b"%PDF-stub") as pdf,
    ):
        response = client.get(
            "/report.pdf", params={"start": START.isoformat(), "end": END.isoformat()}
        )

    store.select.assert_called_once_with(START, END)
    summarize.assert_called_once_with([RECORD])
    pdf.assert_called_once_with(statistics, start=START, end=END)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content == b"%PDF-stub"


@pytest.mark.parametrize("route", ["/stats", "/report.pdf"])
def test_reversed_period_stops_before_business_logic(route, client, store):
    with (
        patch("web_log_reports.main.summarize", autospec=True) as summarize,
        patch("web_log_reports.main.render_pdf", autospec=True) as pdf,
    ):
        response = client.get(route, params={"start": END.isoformat(), "end": START.isoformat()})

    assert response.status_code == 400
    store.select.assert_not_called()
    summarize.assert_not_called()
    pdf.assert_not_called()


def test_log_period_returns_null_bounds_for_empty_repository(client, store):
    store.bounds.return_value = (None, None)

    response = client.get("/log-period")

    assert response.status_code == 200
    assert response.json() == {"start": None, "end": None}
    store.bounds.assert_called_once_with()
