"""Generate a PDF from the application’s summary statistics."""

from datetime import datetime

from jinja2 import Environment, PackageLoader, select_autoescape

TEMPLATES = Environment(
    loader=PackageLoader("web_log_reports"),
    autoescape=select_autoescape(("html",)),
)


def render_pdf(
    statistics: dict[str, int | float],
    *,
    start: datetime | None = None,
    end: datetime | None = None,
) -> bytes:
    # Load native rendering libraries only for PDF requests.
    from weasyprint import HTML

    html = TEMPLATES.get_template("report.html").render(statistics=statistics, start=start, end=end)
    return HTML(string=html).write_pdf()
