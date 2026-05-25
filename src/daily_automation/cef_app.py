#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Local browser shell for the Daily Automation app.

The UI is CEF-ready, but the default macOS path intentionally avoids a hard
cefpython dependency. It serves the same HTML and JSON API to any local browser,
which makes the app runnable on modern macOS/Python combinations first.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import queue
import socket
import subprocess
import sys
import tempfile
import threading
import webbrowser
from dataclasses import dataclass
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlparse

from .config_manager import ConfigManager
from .password_crypto import PasswordCrypto


def project_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parents[2]


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return project_root() / "runtime_local"


def daily_assistant_script() -> Path:
    return project_root() / "daily_assistant.py"


def decode_pwd(value: str) -> str:
    if not value:
        return ""
    if value.startswith("fernet:"):
        try:
            return PasswordCrypto(app_dir()).decrypt(value)
        except Exception:
            return value
    if value.startswith("enc:"):
        try:
            return base64.b64decode(value[4:]).decode("utf-8")
        except Exception:
            return value
    return value


def encode_pwd(value: str) -> str:
    if value and not value.startswith(("enc:", "fernet:")):
        try:
            return PasswordCrypto(app_dir()).encrypt(value)
        except Exception:
            return "enc:" + base64.b64encode(value.encode("utf-8")).decode("utf-8")
    return value


def latest_file(pattern: str) -> Path | None:
    data_dir = app_dir() / "data"
    if not data_dir.exists():
        return None
    files = sorted(data_dir.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)
    return files[0] if files else None


def read_text(path: Path, limit: int = 20000) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        return f"读取失败：{exc}"
    return text[:limit]


def line_tag(line: str) -> str:
    lower = line.lower()
    if any(token in lower for token in ("error", "failed", "exception", "traceback")):
        return "error"
    if any(token in line for token in ("错误", "失败", "异常", "严重")):
        return "error"
    if "warning" in lower or any(token in line for token in ("警告", "未配置", "未完成")):
        return "warning"
    return "info"


def summarize_issues(lines: Iterable[str]) -> list[str]:
    issues: list[str] = []
    for line in lines:
        if line_tag(line) in {"error", "warning"}:
            clean = line.strip()
            if clean and clean not in issues:
                issues.append(clean)
    return issues[:8]


@dataclass
class BackendResult:
    returncode: int
    lines: list[str]
    issues: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {"returncode": self.returncode, "lines": self.lines, "issues": self.issues}


class CefAppController:
    """Application controller used by both HTTP and optional CEF shells."""

    def __init__(self, manager: ConfigManager | None = None):
        self.manager = manager or ConfigManager()
        self.manager.ensure_default_config()
        self.manager.ensure_default_schedule()

    def get_state(self) -> dict[str, Any]:
        config = self.manager.get_config()
        sources = config.get("news_sources", [])
        enabled_sources = [source for source in sources if source.get("enabled", True)]
        email = config.get("email", {})
        latest_report = latest_file("academic_briefing_*.md")
        latest_plan = latest_file("daily_plan_*.html")

        return {
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "metrics": {
                "latest_report": latest_report.name if latest_report else "未生成",
                "enabled_sources": len(enabled_sources),
                "email": "已配置" if email.get("enabled") else "未启用",
                "runtime_dir": app_dir().name,
            },
            "briefing": {
                "path": str(latest_report) if latest_report else "",
                "content": read_text(latest_report) if latest_report else "还没有生成过简报。点击上方按钮开始第一次运行。",
            },
            "daily_plan_path": str(latest_plan) if latest_plan else "",
            "paths": {"project": str(project_root()), "runtime": str(app_dir())},
            "config": {
                "email": {**email, "sender_password": decode_pwd(email.get("sender_password", ""))},
                "api_keys": config.get("api_keys", {}),
                "weather_city": config.get("weather_city", "Beijing"),
                "news_sources": sources,
            },
        }

    def get_state_json(self) -> str:
        return json.dumps(self.get_state(), ensure_ascii=False)

    def save_email_config_json(self, payload: str) -> str:
        data = json.loads(payload)
        self.manager.update_email_config({
            "enabled": bool(data.get("enabled")),
            "smtp_server": str(data.get("smtp_server", "")),
            "smtp_port": int(data.get("smtp_port", 465)),
            "sender_email": str(data.get("sender_email", "")),
            "sender_password": encode_pwd(str(data.get("sender_password", ""))),
            "receiver_email": str(data.get("receiver_email", "")),
            "subject_prefix": str(data.get("subject_prefix", "[学术简报]")),
        })
        self.manager.update_weather_city(str(data.get("weather_city", "Beijing")))
        return self.get_state_json()

    def save_api_keys_json(self, payload: str) -> str:
        data = json.loads(payload)
        self.manager.update_api_keys({
            "semantic_scholar": str(data.get("semantic_scholar", "")),
            "openalex": str(data.get("openalex", "")),
            "core": str(data.get("core", "")),
            "qweather": str(data.get("qweather", "")),
        })
        return self.get_state_json()

    def run_backend_json(self, mode: str) -> str:
        return json.dumps(run_backend(mode).to_dict(), ensure_ascii=False)

    def save_email_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        return json.loads(self.save_email_config_json(json.dumps(payload, ensure_ascii=False)))

    def save_api_keys(self, payload: dict[str, Any]) -> dict[str, Any]:
        return json.loads(self.save_api_keys_json(json.dumps(payload, ensure_ascii=False)))

    def run_backend_mode(self, mode: str) -> dict[str, Any]:
        return run_backend(mode).to_dict()


def run_backend(mode: str) -> BackendResult:
    app_dir().mkdir(parents=True, exist_ok=True)
    (app_dir() / "logs").mkdir(exist_ok=True)

    cmd = [sys.executable, str(daily_assistant_script()), mode]
    output_queue: queue.Queue[str | None] = queue.Queue()
    output_lines: list[str] = []

    def reader(pipe: Any) -> None:
        try:
            for raw in iter(pipe.readline, ""):
                if not raw:
                    break
                output_queue.put(raw.rstrip("\r\n"))
        finally:
            output_queue.put(None)

    process = subprocess.Popen(
        cmd,
        cwd=str(project_root()),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert process.stdout is not None
    threading.Thread(target=reader, args=(process.stdout,), daemon=True).start()

    reader_done = False
    while process.poll() is None or not reader_done:
        item = output_queue.get()
        if item is None:
            reader_done = True
        else:
            output_lines.append(item)

    return BackendResult(process.wait(), output_lines, summarize_issues(output_lines))


def build_index_html(initial_state: dict[str, Any] | None = None) -> str:
    state = initial_state or CefAppController().get_state()
    state_json = html.escape(json.dumps(state, ensure_ascii=False), quote=False)
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Daily Automation</title>
  <style>
    :root {{ color-scheme: light; --ink:#18202a; --muted:#667085; --line:#d9dee7; --panel:#ffffff; --soft:#f5f7fb; --brand:#206a5d; --accent:#b83b5e; }}
    * {{ box-sizing: border-box; }}
    body {{ margin:0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; color:var(--ink); background:#eef2f6; }}
    header {{ padding:24px 32px 18px; background:#ffffff; border-bottom:1px solid var(--line); }}
    h1 {{ margin:0 0 6px; font-size:28px; font-weight:720; letter-spacing:0; }}
    h2 {{ margin:0 0 16px; font-size:20px; }}
    h3 {{ margin:18px 0 10px; font-size:16px; }}
    p {{ margin:0; color:var(--muted); }}
    main {{ padding:22px 32px 32px; max-width:1280px; margin:0 auto; }}
    .tabs {{ display:flex; gap:8px; margin-bottom:18px; border-bottom:1px solid var(--line); }}
    .tab {{ border:0; background:transparent; padding:12px 14px; font-size:15px; color:var(--muted); cursor:pointer; border-bottom:3px solid transparent; }}
    .tab.active {{ color:var(--brand); border-color:var(--brand); font-weight:700; }}
    .view {{ display:none; }}
    .view.active {{ display:block; }}
    .metrics {{ display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:12px; margin-bottom:18px; }}
    .metric, .panel {{ background:var(--panel); border:1px solid var(--line); border-radius:8px; }}
    .metric {{ padding:14px; min-height:82px; }}
    .metric span {{ display:block; color:var(--muted); font-size:13px; margin-bottom:8px; }}
    .metric strong {{ display:block; font-size:17px; overflow-wrap:anywhere; }}
    .panel {{ padding:18px; margin-bottom:16px; }}
    .actions {{ display:flex; gap:10px; flex-wrap:wrap; margin-bottom:16px; }}
    button.primary, button.secondary {{ min-height:40px; border-radius:7px; padding:0 14px; cursor:pointer; font-weight:650; }}
    button.primary {{ border:1px solid var(--brand); background:var(--brand); color:white; }}
    button.secondary {{ border:1px solid var(--line); background:white; color:var(--ink); }}
    pre {{ margin:0; white-space:pre-wrap; overflow:auto; max-height:460px; padding:14px; background:#111827; color:#e5e7eb; border-radius:7px; }}
    form {{ display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:14px; }}
    label {{ display:grid; gap:6px; color:var(--muted); font-size:13px; }}
    input {{ width:100%; min-height:38px; border:1px solid var(--line); border-radius:7px; padding:8px 10px; font-size:14px; }}
    label.checkbox {{ display:flex; align-items:center; gap:8px; }}
    label.checkbox input {{ width:auto; min-height:auto; }}
    .full {{ grid-column:1 / -1; }}
    .sources {{ display:grid; gap:8px; padding:0; list-style:none; }}
    .sources li {{ display:flex; justify-content:space-between; gap:12px; padding:10px 0; border-bottom:1px solid var(--line); }}
    .status {{ min-height:24px; color:var(--accent); margin-bottom:12px; }}
    @media (max-width: 760px) {{ header, main {{ padding-left:16px; padding-right:16px; }} .metrics, form {{ grid-template-columns:1fr; }} }}
  </style>
</head>
<body>
  <header>
    <h1>Daily Automation</h1>
    <p>本地浏览器界面：查看今日简报、执行任务并维护配置。</p>
  </header>
  <main>
    <nav class="tabs" aria-label="主导航">
      <button class="tab active" data-tab="briefing">今日简报</button>
      <button class="tab" data-tab="console">控制台</button>
      <button class="tab" data-tab="settings">配置</button>
    </nav>
    <section id="briefing" class="view active">
      <div class="metrics" id="metrics"></div>
      <div class="actions"><button class="primary" id="run-all">生成并发送今日简报</button></div>
      <div class="panel"><h2>简报预览</h2><p id="briefing-path"></p><pre id="briefing-content"></pre></div>
    </section>
    <section id="console" class="view">
      <div class="actions">
        <button class="secondary" id="run-crawl">只生成学术简报</button>
        <button class="secondary" id="run-remind">只检查提醒</button>
        <button class="secondary" id="refresh">刷新页面</button>
      </div>
      <p class="status" id="console-status"></p>
      <div class="panel"><h2>运行路径</h2><pre id="paths"></pre></div>
      <div class="panel"><h2>运行输出</h2><pre id="run-output">尚未执行任务。</pre></div>
    </section>
    <section id="settings" class="view">
      <div class="panel">
        <h2>邮箱</h2>
        <form id="email-form">
          <label class="checkbox full"><input name="enabled" type="checkbox">启用邮件发送</label>
          <label>SMTP 服务器<input name="smtp_server"></label>
          <label>SMTP 端口<input name="smtp_port" type="number" min="1" max="65535"></label>
          <label>发件邮箱<input name="sender_email"></label>
          <label>授权码<input name="sender_password" type="password"></label>
          <label>收件邮箱<input name="receiver_email"></label>
          <label>邮件主题前缀<input name="subject_prefix"></label>
          <label>天气城市<input name="weather_city"></label>
          <button class="primary full" type="submit">保存邮箱和天气配置</button>
        </form>
      </div>
      <div class="panel">
        <h2>API 密钥</h2>
        <form id="api-form">
          <label>Semantic Scholar API Key<input name="semantic_scholar" type="password"></label>
          <label>OpenAlex API Key<input name="openalex" type="password"></label>
          <label>CORE API Key<input name="core" type="password"></label>
          <label>QWeather / 和风天气 API Key<input name="qweather" type="password"></label>
          <button class="primary full" type="submit">保存 API 密钥</button>
        </form>
      </div>
      <div class="panel"><h2>信息源概览</h2><ul class="sources" id="sources"></ul></div>
    </section>
  </main>
  <script id="initial-state" type="application/json">{state_json}</script>
  <script>
    let state = JSON.parse(document.getElementById("initial-state").textContent);
    const api = {{
      async getState() {{
        const response = await fetch("/api/state");
        return await response.json();
      }},
      async saveEmailConfig(payload) {{
        const response = await fetch("/api/email", {{
          method: "POST",
          headers: {{"Content-Type": "application/json"}},
          body: JSON.stringify(payload),
        }});
        return await response.json();
      }},
      async saveApiKeys(payload) {{
        const response = await fetch("/api/api-keys", {{
          method: "POST",
          headers: {{"Content-Type": "application/json"}},
          body: JSON.stringify(payload),
        }});
        return await response.json();
      }},
      async runBackend(mode) {{
        const response = await fetch("/api/run", {{
          method: "POST",
          headers: {{"Content-Type": "application/json"}},
          body: JSON.stringify({{mode}}),
        }});
        return await response.json();
      }},
    }};
    const bridge = {{
      getState: window.cefBridge?.getState || window.getState,
      saveEmailConfig: window.cefBridge?.saveEmailConfig || window.saveEmailConfig,
      saveApiKeys: window.cefBridge?.saveApiKeys || window.saveApiKeys,
      runBackend: window.cefBridge?.runBackend || window.runBackend,
    }};
    function setText(id, value) {{ document.getElementById(id).textContent = value || ""; }}
    function render(nextState) {{
      state = nextState || state;
      const metrics = state.metrics;
      document.getElementById("metrics").innerHTML = [
        ["最新简报", metrics.latest_report],
        ["启用来源", metrics.enabled_sources],
        ["邮箱", metrics.email],
        ["运行目录", metrics.runtime_dir],
      ].map(([label, value]) => `<div class="metric"><span>${{label}}</span><strong>${{value}}</strong></div>`).join("");
      setText("briefing-path", state.briefing.path ? `文件：${{state.briefing.path}}` : "");
      setText("briefing-content", state.briefing.content);
      setText("paths", `项目目录：${{state.paths.project}}\\n运行数据：${{state.paths.runtime}}`);
      const email = state.config.email || {{}};
      const api = state.config.api_keys || {{}};
      for (const [key, value] of Object.entries({{...email, weather_city: state.config.weather_city}})) {{
        const input = document.querySelector(`#email-form [name="${{key}}"]`);
        if (input) input.type === "checkbox" ? input.checked = Boolean(value) : input.value = value || "";
      }}
      for (const [key, value] of Object.entries(api)) {{
        const input = document.querySelector(`#api-form [name="${{key}}"]`);
        if (input) input.value = value || "";
      }}
      document.getElementById("sources").innerHTML = (state.config.news_sources || []).map(source => (
        `<li><span>${{source.enabled === false ? "停用" : "启用"}} | ${{source.name || "未命名"}}</span><span>${{source.type || ""}}</span></li>`
      )).join("") || "<li>尚未配置新闻源。</li>";
    }}
    async function refresh() {{
      if (bridge.getState) {{
        render(JSON.parse(await bridge.getState()));
      }} else {{
        render(await api.getState());
      }}
    }}
    async function runMode(mode) {{
      setText("console-status", "任务运行中，请稍候。");
      setText("run-output", "");
      const result = bridge.runBackend ? JSON.parse(await bridge.runBackend(mode)) : await api.runBackend(mode);
      setText("run-output", result.lines.join("\\n") || "没有输出。");
      setText("console-status", result.returncode === 0 ? "任务完成。" : `任务失败，返回码：${{result.returncode}}`);
      await refresh();
    }}
    document.querySelectorAll(".tab").forEach(tab => tab.addEventListener("click", () => {{
      document.querySelectorAll(".tab,.view").forEach(item => item.classList.remove("active"));
      tab.classList.add("active");
      document.getElementById(tab.dataset.tab).classList.add("active");
    }}));
    document.getElementById("run-all").addEventListener("click", () => runMode("all"));
    document.getElementById("run-crawl").addEventListener("click", () => runMode("crawl"));
    document.getElementById("run-remind").addEventListener("click", () => runMode("remind"));
    document.getElementById("refresh").addEventListener("click", refresh);
    document.getElementById("email-form").addEventListener("submit", async event => {{
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      const payload = Object.fromEntries(form.entries());
      payload.enabled = event.currentTarget.enabled.checked;
      if (bridge.saveEmailConfig) {{
        render(JSON.parse(await bridge.saveEmailConfig(JSON.stringify(payload))));
      }} else {{
        render(await api.saveEmailConfig(payload));
      }}
    }});
    document.getElementById("api-form").addEventListener("submit", async event => {{
      event.preventDefault();
      const payload = Object.fromEntries(new FormData(event.currentTarget).entries());
      if (bridge.saveApiKeys) {{
        render(JSON.parse(await bridge.saveApiKeys(JSON.stringify(payload))));
      }} else {{
        render(await api.saveApiKeys(payload));
      }}
    }});
    render(state);
  </script>
</body>
</html>"""


def write_index_html(initial_state: dict[str, Any] | None = None) -> Path:
    ui_dir = Path(tempfile.gettempdir()) / "daily_automation_cef"
    ui_dir.mkdir(parents=True, exist_ok=True)
    index_file = ui_dir / "index.html"
    index_file.write_text(build_index_html(initial_state), encoding="utf-8")
    return index_file


def find_free_port(host: str = "127.0.0.1") -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


class LocalAppServer(ThreadingHTTPServer):
    def __init__(self, server_address: tuple[str, int], controller: CefAppController):
        super().__init__(server_address, LocalAppRequestHandler)
        self.controller = controller


class LocalAppRequestHandler(BaseHTTPRequestHandler):
    server: LocalAppServer

    def log_message(self, format: str, *args: Any) -> None:
        return

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path in {"/", "/index.html"}:
            self._send_html(build_index_html(self.server.controller.get_state()))
            return
        if path == "/api/state":
            self._send_json(self.server.controller.get_state())
            return
        self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            payload = self._read_json_body()
            if path == "/api/email":
                self._send_json(self.server.controller.save_email_config(payload))
                return
            if path == "/api/api-keys":
                self._send_json(self.server.controller.save_api_keys(payload))
                return
            if path == "/api/run":
                mode = str(payload.get("mode", "all"))
                if mode not in {"all", "crawl", "remind"}:
                    self._send_json({"error": "invalid mode"}, status=HTTPStatus.BAD_REQUEST)
                    return
                self._send_json(self.server.controller.run_backend_mode(mode))
                return
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)
            return
        self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        return data

    def _send_html(self, body: str) -> None:
        data = body.encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, body: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def create_server(host: str = "127.0.0.1", port: int = 0, controller: CefAppController | None = None) -> LocalAppServer:
    selected_port = port or find_free_port(host)
    return LocalAppServer((host, selected_port), controller or CefAppController())


def run_browser_shell(host: str = "127.0.0.1", port: int = 0, open_browser: bool = True) -> int:
    server = create_server(host, port)
    actual_port = int(server.server_address[1])
    url = f"http://{host}:{actual_port}/"
    print(f"[INFO] Daily Automation UI: {url}")
    print("[INFO] Press Ctrl+C to stop.")
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[INFO] Stopping Daily Automation UI.")
    finally:
        server.server_close()
    return 0


def run_cef_shell(host: str = "127.0.0.1", port: int = 0) -> int:
    server = create_server(host, port)
    actual_port = int(server.server_address[1])
    url = f"http://{host}:{actual_port}/"
    try:
        from cefpython3 import cefpython as cef
    except ModuleNotFoundError:
        print("[WARN] cefpython3 is not installed; falling back to the mac-friendly browser shell.")
        server.server_close()
        return run_browser_shell(host, port)

    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    sys.excepthook = cef.ExceptHook
    cef.Initialize()
    try:
        cef.CreateBrowserSync(url=url, window_title="Daily Automation")
        cef.MessageLoop()
    finally:
        cef.Shutdown()
        server.shutdown()
        server.server_close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the Daily Automation local UI.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--shell", choices=("browser", "cef"), default="browser")
    parser.add_argument("--no-open", action="store_true", help="Do not open the browser automatically.")
    args = parser.parse_args(argv)

    if args.shell == "cef":
        return run_cef_shell(args.host, args.port)
    return run_browser_shell(args.host, args.port, open_browser=not args.no_open)


if __name__ == "__main__":
    raise SystemExit(main())
