import unittest

from daily_automation.cef_app import CefAppController, create_server


class TestCefBrowserAutomation(unittest.TestCase):
    def test_cef_html_shell_supports_browser_navigation(self):
        try:
            from playwright.sync_api import sync_playwright
        except ModuleNotFoundError as exc:
            raise unittest.SkipTest("playwright is not installed") from exc

        import threading

        class BrowserTestController(CefAppController):
            def __init__(self):
                pass

            def get_state(self):
                return {
                    "metrics": {
                        "latest_report": "report.md",
                        "enabled_sources": 3,
                        "email": "未启用",
                        "runtime_dir": "runtime_local",
                    },
                    "briefing": {"path": "/tmp/report.md", "content": "browser automation ready"},
                    "daily_plan_path": "",
                    "paths": {"project": "/tmp/project", "runtime": "/tmp/runtime_local"},
                    "config": {
                        "email": {"smtp_server": "smtp.qq.com", "smtp_port": 465, "subject_prefix": "[学术简报]"},
                        "api_keys": {"semantic_scholar": "", "openalex": "", "core": "", "qweather": ""},
                        "weather_city": "Beijing",
                        "news_sources": [{"name": "arXiv AI", "type": "rss", "enabled": True}],
                    },
                }

            def run_backend_mode(self, mode):
                return {"returncode": 0, "lines": [f"浏览器测试模式：{mode}"], "issues": []}

        server = create_server(controller=BrowserTestController())
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{server.server_address[1]}/")

                self.assertTrue(page.get_by_text("browser automation ready").is_visible())

                page.get_by_role("button", name="配置").click()
                self.assertEqual(page.get_by_label("SMTP 服务器").input_value(), "smtp.qq.com")
                self.assertTrue(page.get_by_text("arXiv AI").is_visible())

                page.get_by_role("button", name="控制台").click()
                page.get_by_role("button", name="只生成学术简报").click()
                self.assertTrue(page.get_by_text("任务完成。").is_visible())
                self.assertTrue(page.get_by_text("浏览器测试模式：crawl").is_visible())

                browser.close()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
