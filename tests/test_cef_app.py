import json
import unittest

from daily_automation import cef_app
from daily_automation.config_manager import ConfigManager


class TestCefApp(unittest.TestCase):
    def setUp(self):
        self.original_app_dir = cef_app.app_dir

    def tearDown(self):
        cef_app.app_dir = self.original_app_dir

    def test_summarize_issues_deduplicates_warning_and_error_lines(self):
        issues = cef_app.summarize_issues([
            "ok",
            "WARNING missing optional key",
            "WARNING missing optional key",
            "发生错误：邮箱未配置",
        ])

        self.assertEqual(issues, ["WARNING missing optional key", "发生错误：邮箱未配置"])

    def test_controller_state_and_email_save_use_config_manager(self):
        import tempfile
        import shutil
        from pathlib import Path

        tmpdir = Path(tempfile.mkdtemp())
        cef_app.app_dir = lambda: tmpdir
        try:
            manager = ConfigManager(tmpdir)
            controller = cef_app.CefAppController(manager)

            payload = {
                "enabled": True,
                "smtp_server": "smtp.example.com",
                "smtp_port": "465",
                "sender_email": "sender@example.com",
                "sender_password": "secret",
                "receiver_email": "receiver@example.com",
                "subject_prefix": "[Test]",
                "weather_city": "Shanghai",
            }
            state = json.loads(controller.save_email_config_json(json.dumps(payload)))

            self.assertEqual(state["metrics"]["email"], "已配置")
            self.assertEqual(state["config"]["weather_city"], "Shanghai")
            saved_email = manager.get_email_config()
            self.assertEqual(saved_email["smtp_server"], "smtp.example.com")
            self.assertTrue(saved_email["sender_password"].startswith(("fernet:", "enc:")))
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_controller_saves_api_keys(self):
        import tempfile
        import shutil
        from pathlib import Path

        tmpdir = Path(tempfile.mkdtemp())
        cef_app.app_dir = lambda: tmpdir
        try:
            manager = ConfigManager(tmpdir)
            controller = cef_app.CefAppController(manager)

            state = json.loads(controller.save_api_keys_json(json.dumps({
                "semantic_scholar": "ss",
                "openalex": "oa",
                "core": "core",
                "qweather": "qw",
            })))

            self.assertEqual(state["config"]["api_keys"]["semantic_scholar"], "ss")
            self.assertEqual(manager.get_api_key("qweather"), "qw")
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_build_index_html_contains_cef_shell_and_initial_state(self):
        page_html = cef_app.build_index_html({
            "metrics": {
                "latest_report": "report.md",
                "enabled_sources": 2,
                "email": "已配置",
                "runtime_dir": "runtime_local",
            },
            "briefing": {"path": "/tmp/report.md", "content": "hello"},
            "paths": {"project": "/project", "runtime": "/runtime"},
            "config": {"email": {}, "api_keys": {}, "weather_city": "Beijing", "news_sources": []},
        })

        self.assertIn("Daily Automation", page_html)
        self.assertIn('data-tab="settings"', page_html)
        self.assertIn("window.getState", page_html)
        self.assertIn("report.md", page_html)

    def test_local_http_server_serves_state_api(self):
        import json
        import threading
        import http.client

        class TestController:
            def get_state(self):
                return {
                    "metrics": {"latest_report": "report.md"},
                    "briefing": {"content": "hello"},
                    "paths": {},
                    "config": {"email": {}, "api_keys": {}, "news_sources": []},
                }

        server = cef_app.create_server(controller=TestController())
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
            connection.request("GET", "/api/state")
            response = connection.getresponse()
            payload = json.loads(response.read().decode("utf-8"))
            connection.close()

            self.assertEqual(payload["metrics"]["latest_report"], "report.md")
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
