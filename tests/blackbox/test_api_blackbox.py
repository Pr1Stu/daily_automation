from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


BASE_URL = os.environ.get("DAILY_AUTOMATION_TEST_BASE_URL", "http://127.0.0.1:8502")
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def request(method: str, path: str, body: dict | None = None, token: str | None = None) -> tuple[int, dict | list | str]:
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(BASE_URL + path, data=data, headers=headers, method=method)
    try:
        with OPENER.open(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else ""
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        return exc.code, json.loads(raw) if raw else ""


def wait_for_server() -> None:
    deadline = time.time() + 30
    while time.time() < deadline:
        try:
            status, payload = request("GET", "/health")
            if status == 200 and isinstance(payload, dict) and payload.get("status") == "ok":
                return
        except Exception:
            pass
        time.sleep(0.5)
    raise RuntimeError("server did not become healthy")


def main() -> int:
    if os.environ.get("DAILY_AUTOMATION_EXTERNAL_SERVER") == "1":
        return run_blackbox_flow()

    project_root = Path(__file__).resolve().parents[2]
    runtime_dir = project_root / "runtime_local" / "blackbox"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["PYTHONPATH"] = str(project_root / "src")
    env["DAILY_AUTOMATION_RUNTIME_DIR"] = str(runtime_dir)
    env["DAILY_AUTOMATION_DATABASE"] = str(runtime_dir / f"server_{int(time.time())}.db")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "daily_automation_server.main:app", "--host", "127.0.0.1", "--port", "8502"],
        cwd=str(project_root),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        try:
            wait_for_server()
        except Exception:
            proc.terminate()
            output = proc.communicate(timeout=5)[0] if proc.stdout else ""
            print(output)
            raise
        return run_blackbox_flow()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def run_blackbox_flow() -> int:
    stamp = int(time.time())
    email = f"blackbox_{stamp}@example.com"
    status, payload = request("POST", "/api/v1/auth/register", {
        "email": email,
        "password": "admin123",
        "display_name": "Blackbox User",
    })
    assert status == 201, payload
    assert isinstance(payload, dict)
    token = payload["access_token"]

    status, payload = request("POST", "/api/v1/auth/login", {"email": email, "password": "admin123"})
    assert status == 200, payload
    assert isinstance(payload, dict)

    status, payload = request("GET", "/api/v1/users/me", token=token)
    assert status == 200, payload
    assert isinstance(payload, dict) and payload["email"] == email

    status, payload = request("GET", "/api/v1/sources?include_disabled=true")
    assert status == 200, payload
    assert isinstance(payload, list) and payload
    source_id = payload[0]["id"]

    status, payload = request("POST", "/api/v1/subscriptions", {
        "source_id": source_id,
        "keywords": ["ai", "governance"],
        "notify_channels": ["email"],
    }, token=token)
    assert status == 201, payload

    status, payload = request("POST", "/api/v1/reports/generate", token=token)
    assert status == 200, payload
    assert isinstance(payload, dict)
    assert payload["summary"]["language"] == "zh"
    assert "已订阅信息源" in payload["markdown"]

    print("API blackbox test passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
