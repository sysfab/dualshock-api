import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from dualshock_api.cli import main, run_server
from dualshock_api.web_ui_server import create_web_ui_app


class WebUITests(unittest.TestCase):
    def test_web_ui_serves_static_assets_and_config(self) -> None:
        app = create_web_ui_app(
            http_url="http://127.0.0.1:8000",
            ws_url="ws://127.0.0.1:8000/ws",
        )
        client = TestClient(app)

        cfg = client.get("/ui-config.json")
        self.assertEqual(cfg.status_code, 200)
        self.assertEqual(
            cfg.json(),
            {
                "httpUrl": "http://127.0.0.1:8000",
                "wsUrl": "ws://127.0.0.1:8000/ws",
            },
        )

        html = client.get("/")
        self.assertEqual(html.status_code, 200)
        self.assertIn("DualShock API", html.text)
        self.assertIn("/oled.css", html.text)
        self.assertIn("/app.js", html.text)

        css = client.get("/oled.css")
        self.assertEqual(css.status_code, 200)
        self.assertIn("--bg: #000000", css.text)

        js = client.get("/app.js")
        self.assertEqual(js.status_code, 200)
        self.assertIn("/ui-config.json", js.text)

    def test_opt_in_web_ui_launches_on_specified_port(self) -> None:
        with patch(
            "dualshock_api.cli._serve_servers", new_callable=AsyncMock
        ) as mock_multi:
            run_server(mode="both", host="127.0.0.1", port=8000, web_ui_port=3005)
            mock_multi.assert_awaited_once()
            servers = mock_multi.call_args.args[1]
            self.assertEqual([s.config.port for s in servers], [8000, 3005])

        with patch(
            "dualshock_api.cli._serve_servers", new_callable=AsyncMock
        ) as mock_multi:
            run_server(
                mode="both",
                host="127.0.0.1",
                http_port=8080,
                ws_port=8081,
                web_ui=True,
                web_ui_port=3006,
            )
            mock_multi.assert_awaited_once()
            servers = mock_multi.call_args.args[1]
            self.assertEqual([s.config.port for s in servers], [8080, 8081, 3006])

    def test_web_ui_port_collision_rejected(self) -> None:
        with self.assertRaises(ValueError):
            run_server(mode="both", port=8000, web_ui_port=8000)

    def test_cli_parses_web_ui_flags(self) -> None:
        with patch("dualshock_api.cli.run_server") as mock_run:
            rc = main(
                ["serve", "--mode", "both", "--port", "8000", "--web-ui-port", "3030"]
            )
            self.assertEqual(rc, 0)
            self.assertEqual(mock_run.call_args.kwargs["web_ui_port"], 3030)


if __name__ == "__main__":
    unittest.main()
