"""Run end-to-end tests in a disposable Docker Compose project."""

import os
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports" / "e2e"


@dataclass(frozen=True)
class ComposeProject:
    name: str

    def run(
        self, *args: str, timeout: int = 30, check: bool = True
    ) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            ["docker", "compose", "--project-name", self.name, *args],
            cwd=ROOT,
            env={**os.environ, "WEB_LOG_PORT": "0", "COMPOSE_ANSI": "never"},
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        if check and result.returncode:
            raise RuntimeError(f"docker compose {' '.join(args)} failed:\n{result.stdout}")
        return result


@pytest.fixture(scope="session")
def compose_project() -> Iterator[ComposeProject]:
    project = ComposeProject(f"weblogs-e2e-{uuid4().hex[:12]}")
    project.run("version")
    REPORTS.mkdir(parents=True, exist_ok=True)
    try:
        build = project.run(
            "up", "--build", "--detach", "--wait", "--wait-timeout", "60", timeout=600, check=False
        )
        (REPORTS / "compose-build.log").write_text(build.stdout, encoding="utf-8")
        if build.returncode:
            pytest.fail(f"Test Compose project failed to start:\n{build.stdout}")
        yield project
    finally:
        try:
            logs = project.run("logs", "--no-color", check=False)
            (REPORTS / "compose.log").write_text(logs.stdout, encoding="utf-8")
        finally:
            project.run("down", "--volumes", "--rmi", "local", timeout=90)


@pytest.fixture(scope="session")
def app_url(compose_project: ComposeProject) -> str:
    binding = compose_project.run("port", "web", "80").stdout.strip()
    host, port = binding.rsplit(":", 1)
    assert host == "127.0.0.1" and int(port) > 0, binding
    return f"http://{binding}"


@pytest.fixture(scope="session")
def api(app_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=app_url, timeout=10, trust_env=False) as client:
        assert client.get("/api/health").json() == {"status": "ok"}
        yield client


@pytest.fixture(scope="session")
def historical_log(api: httpx.Client) -> None:
    fixture = ROOT / "tests" / "fixtures" / "lab6_access.log"
    lines = fixture.read_text(encoding="utf-8").splitlines()
    response = api.post("/api/logs", json={"lines": lines})
    assert response.status_code == 201
    assert response.json() == {"accepted": len(lines)}
