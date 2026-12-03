"""Check real Nginx delivery, SQLite storage and container restart."""

import json
from time import monotonic, sleep
from uuid import uuid4

import httpx

READ_LOGS = """
import json
import sqlite3
import sys
from contextlib import closing

with closing(sqlite3.connect('/data/logs.sqlite3')) as database:
    rows = database.execute(
        'SELECT path, status, delivery_key FROM access_logs '
        'WHERE path IN (?, ?, ?) ORDER BY id', sys.argv[1:]
    ).fetchall()
    print(json.dumps(rows))
"""


def collected_requests(compose_project, paths: list[str], count: int) -> list[list[str | int]]:
    deadline = monotonic() + 25
    while True:
        result = compose_project.run("exec", "-T", "back", "python", "-c", READ_LOGS, *paths)
        rows = json.loads(result.stdout)
        if len(rows) >= count:
            assert len(rows) == count, rows
            return rows
        if monotonic() >= deadline:
            raise AssertionError(f"Expected {count} collected requests, got {rows}")
        sleep(0.5)


def test_fluent_bit_delivery_and_storage_after_restart(compose_project, api: httpx.Client):
    mark = uuid4().hex[:8]
    ok_path = f"/?e2e={mark}"
    missing_path = f"/e2e-missing-{mark}"
    next_path = f"/?e2e-after-restart={mark}"
    paths = [ok_path, missing_path, next_path]

    assert api.get(ok_path).status_code == 200
    assert api.get(ok_path).status_code == 200
    assert api.get(missing_path).status_code == 404
    initial = collected_requests(compose_project, paths, count=3)
    assert sorted((path, status) for path, status, _ in initial) == sorted(
        [(ok_path, 200), (ok_path, 200), (missing_path, 404)]
    )
    assert len({key for _, _, key in initial if key}) == 3

    compose_project.run("restart", "--no-deps", "back", "fluent-bit", timeout=60)
    compose_project.run(
        "up", "--no-recreate", "--detach", "--wait", "--wait-timeout", "40", timeout=50
    )
    deadline = monotonic() + 10
    response = api.get("/api/health")
    while response.status_code in {502, 503, 504} and monotonic() < deadline:
        sleep(0.25)
        response = api.get("/api/health")
    assert response.status_code == 200, f"API through Nginx after restart: {response.status_code}"
    assert response.json() == {"status": "ok"}

    assert collected_requests(compose_project, paths, count=3) == initial
    assert api.get(next_path).status_code == 200
    after = collected_requests(compose_project, paths, count=4)
    assert after[:3] == initial
    assert after[3][:2] == [next_path, 200]
