"""Verify report generation as a user sees it in the browser."""

import re
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect
from pypdf import PdfReader

pytestmark = pytest.mark.usefixtures("historical_log")


def test_user_selects_period_and_downloads_matching_pdf(page: Page, app_url: str, tmp_path: Path):
    page.goto(app_url)
    start = page.get_by_label("Начало периода")
    end = page.get_by_label("Конец периода")
    download_button = page.get_by_role("button", name="Скачать PDF")

    start.fill("2026-11-25T10:00:05")
    end.fill("2026-11-25T10:00:15")
    expect(download_button).to_be_disabled()
    page.get_by_role("button", name="Показать сводку").click()
    expect(page.locator("#requests")).to_have_text("3")
    expect(page.locator("#errors")).to_have_text("1")
    expect(page.locator("#error-rate")).to_have_text("33,33 %")
    expect(page.locator("#bytes-sent")).to_have_text(re.compile(r"1\s400"))

    with page.expect_download() as downloaded:
        download_button.click()
    download = downloaded.value
    assert download.suggested_filename == "access-report.pdf"
    pdf_path = tmp_path / download.suggested_filename
    download.save_as(pdf_path)
    pdf = PdfReader(pdf_path)
    assert len(pdf.pages) == 1
    text = " ".join(pdf.pages[0].extract_text().split())
    for expected in (
        "25.11.2026 10:00:05 UTC+0400",
        "25.11.2026 10:00:15 UTC+0400",
        "Всего запросов 3",
        "HTTP 4xx и 5xx 1",
        "33,33 %",
        "Объём ответов, байт 1400",
    ):
        assert expected in text


def test_user_sees_reversed_period_error_and_empty_result(page: Page, app_url: str):
    page.goto(app_url)
    start = page.get_by_label("Начало периода")
    end = page.get_by_label("Конец периода")
    submit = page.get_by_role("button", name="Показать сводку")
    download = page.get_by_role("button", name="Скачать PDF")

    start.fill("2026-11-25T10:00:15")
    end.fill("2026-11-25T10:00:05")
    submit.click()
    expect(page.get_by_role("status")).to_contain_text("Начало периода должно быть раньше конца")
    expect(download).to_be_disabled()

    start.fill("2000-01-01T00:00")
    end.fill("2000-01-01T00:01")
    submit.click()
    expect(page.get_by_role("status")).to_have_text("За выбранный период записей нет.")
    expect(page.locator("#requests")).to_have_text("0")
