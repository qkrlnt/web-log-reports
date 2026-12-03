"""Accept access logs and serve reports over HTTP."""

from contextlib import asynccontextmanager, closing
from datetime import timedelta, timezone
from hashlib import sha256
from json import dumps
from os import getenv
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from pydantic import AwareDatetime, BaseModel, Field

from web_log_reports.analytics import summarize
from web_log_reports.parser import parse_line
from web_log_reports.reports import render_pdf
from web_log_reports.storage import SQLiteLogRepository

REPORT_TIMEZONE = timezone(timedelta(hours=4))


class LogBatch(BaseModel):
    lines: list[str] = Field(min_length=1, max_length=1000)


class FluentBitRecord(BaseModel):
    log: str
    file: str
    offset: int = Field(ge=0)


class LogPeriod(BaseModel):
    start: AwareDatetime | None = None
    end: AwareDatetime | None = None


def delivery_key(*parts: str | int) -> str:
    return sha256(dumps(parts).encode("utf-8")).hexdigest()


def log_store(request: Request) -> SQLiteLogRepository:
    return request.app.state.log_store


LogStore = Annotated[SQLiteLogRepository, Depends(log_store)]


def create_app(source_file: Path | None = None, database: str | Path = ":memory:") -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI):
        with closing(SQLiteLogRepository(database)) as store:
            if source_file is not None:
                with source_file.open(encoding="utf-8-sig") as log:
                    store.save(
                        (parse_line(line), delivery_key("file", str(source_file), index, line))
                        for index, line in enumerate(log)
                        if line.strip()
                    )
            application.state.log_store = store
            yield

    application = FastAPI(title="Web Log Reports", version="0.1.0", lifespan=lifespan)

    def report_statistics(period: LogPeriod, store: SQLiteLogRepository) -> dict[str, int | float]:
        if period.start is not None and period.end is not None and period.start > period.end:
            raise HTTPException(status_code=400, detail="Start must be before or equal to end")
        return summarize(store.select(period.start, period.end))

    @application.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.post("/logs", status_code=201)
    def ingest(batch: LogBatch, store: LogStore) -> dict[str, int]:
        try:
            parsed = [parse_line(line) for line in batch.lines]
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"accepted": store.save((record, None) for record in parsed)}

    @application.post("/logs/fluent-bit", status_code=201)
    def ingest_fluent_bit(
        batch: list[FluentBitRecord],
        store: LogStore,
        source: Annotated[str, Header(alias="X-Log-Source")],
    ) -> dict[str, int]:
        parsed = []
        for entry in batch:
            try:
                record = parse_line(entry.log)
            except ValueError:
                continue
            key = delivery_key("tail", source, entry.file, entry.offset, entry.log)
            parsed.append((record, key))

        accepted = store.save(parsed)
        return {
            "accepted": accepted,
            "duplicates": len(parsed) - accepted,
            "rejected": len(batch) - len(parsed),
        }

    @application.get("/log-period")
    def log_period(store: LogStore) -> dict[str, str | None]:
        start, end = store.bounds()
        if start is None or end is None:
            return {"start": None, "end": None}
        return {
            "start": start.astimezone(REPORT_TIMEZONE).isoformat(),
            "end": end.astimezone(REPORT_TIMEZONE).isoformat(),
        }

    @application.get("/stats")
    def stats(period: Annotated[LogPeriod, Query()], store: LogStore) -> dict[str, int | float]:
        return report_statistics(period, store)

    @application.get(
        "/report.pdf",
        response_class=Response,
        responses={200: {"content": {"application/pdf": {}}}},
    )
    def download_report(period: Annotated[LogPeriod, Query()], store: LogStore) -> Response:
        statistics = report_statistics(period, store)
        return Response(
            content=render_pdf(statistics, start=period.start, end=period.end),
            media_type="application/pdf",
            headers={"Content-Disposition": 'attachment; filename="access-report.pdf"'},
        )

    return application


source = getenv("WEB_LOG_SOURCE_FILE")
app = create_app(Path(source) if source else None, database=getenv("WEB_LOG_DB_PATH", ":memory:"))
