import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import AsyncMock, patch

import sdl2
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from dualshock_api.cli import create_app, main, run_server
from dualshock_api.dualshock import SONY_VENDOR_ID
from dualshock_api.service import DualShockService
from tests.test_dualshock import FakeSDL


class CLITests(unittest.TestCase):
    def _make_fake_sdl(self) -> FakeSDL:
        return FakeSDL(
            [
                {
                    "name": "PS4 Controller",
                    "sdl_type": sdl2.SDL_CONTROLLER_TYPE_PS4,
                    "vid": SONY_VENDOR_ID,
                    "pid": 0x09CC,
                }
            ]
        )

    def test_create_app_http_mode_only_mounts_http(self) -> None:
        fake = self._make_fake_sdl()
        with patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()):
            app = create_app("http", DualShockService())
            with TestClient(app) as client:
                resp = client.get("/controllers")
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(len(resp.json()["controllers"]), 1)

                with (
                    self.assertRaises(WebSocketDisconnect),
                    client.websocket_connect("/ws"),
                ):
                    pass

    def test_create_app_ws_mode_only_mounts_ws(self) -> None:
        fake = self._make_fake_sdl()
        with patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()):
            app = create_app("ws", DualShockService())
            with TestClient(app) as client:
                resp = client.get("/controllers")
                self.assertEqual(resp.status_code, 404)

                with client.websocket_connect("/ws") as ws:
                    ws.send_json({"id": 1, "action": "detect"})
                    msg = ws.receive_json()
                    self.assertTrue(msg["ok"])
                    self.assertEqual(len(msg["data"]), 1)

    def test_create_app_both_mode_shares_service_between_http_and_ws(self) -> None:
        fake = self._make_fake_sdl()
        with patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()):
            app = create_app("both", DualShockService())
            with TestClient(app) as client:
                connect_resp = client.post("/controller/connect", json={})
                self.assertEqual(connect_resp.status_code, 200)
                self.assertTrue(connect_resp.json()["connected"])

                with client.websocket_connect("/ws") as ws:
                    ws.send_json({"id": 2, "action": "get_status"})
                    msg = ws.receive_json()
                    self.assertTrue(msg["ok"])
                    self.assertTrue(msg["data"]["connected"])

                    ws.send_json(
                        {
                            "id": 3,
                            "action": "set_led",
                            "params": {"r": 10, "g": 20, "b": 30},
                        }
                    )
                    led_msg = ws.receive_json()
                    self.assertTrue(led_msg["ok"])
                    self.assertEqual(fake.led_calls[-1], (10, 20, 30))

    def test_cli_detect_command(self) -> None:
        fake = self._make_fake_sdl()
        buf = io.StringIO()
        with (
            patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()),
            redirect_stdout(buf),
        ):
            rc = main(["detect"])
        self.assertEqual(rc, 0)
        self.assertIn("PS4 Controller", buf.getvalue())

    def test_cli_serve_dispatches_modes(self) -> None:
        with patch("dualshock_api.cli.run_server") as mock_run:
            rc = main(
                [
                    "serve",
                    "--mode",
                    "http",
                    "--host",
                    "0.0.0.0",
                    "--port",
                    "9000",
                    "--auto-connect",
                    "--deadzone",
                    "0.1",
                ]
            )
            self.assertEqual(rc, 0)
            mock_run.assert_called_once_with(
                mode="http",
                host="0.0.0.0",
                port=9000,
                http_port=None,
                ws_port=None,
                web_ui=False,
                web_ui_port=None,
                auto_connect=True,
                device_index=None,
                deadzone=0.1,
                include_dualsense=False,
                log_level="info",
                cors_origins=None,
                max_ws_connections=32,
            )

    def test_run_server_single_port_vs_split_ports(self) -> None:
        with patch("dualshock_api.cli.uvicorn.run") as mock_uvicorn_run:
            run_server(mode="http", host="127.0.0.1", port=8001)
            self.assertEqual(mock_uvicorn_run.call_count, 1)
            self.assertEqual(mock_uvicorn_run.call_args.kwargs["port"], 8001)

        with patch("dualshock_api.cli.uvicorn.run") as mock_uvicorn_run:
            run_server(mode="ws", host="127.0.0.1", port=8002)
            self.assertEqual(mock_uvicorn_run.call_count, 1)
            self.assertEqual(mock_uvicorn_run.call_args.kwargs["port"], 8002)

        with patch("dualshock_api.cli.uvicorn.run") as mock_uvicorn_run:
            run_server(mode="both", host="127.0.0.1", port=8000)
            self.assertEqual(mock_uvicorn_run.call_count, 1)
            self.assertEqual(mock_uvicorn_run.call_args.kwargs["port"], 8000)

        with patch(
            "dualshock_api.cli._serve_servers", new_callable=AsyncMock
        ) as mock_multi:
            run_server(mode="both", host="127.0.0.1", http_port=8080, ws_port=8081)
            mock_multi.assert_awaited_once()
            servers = mock_multi.call_args.args[1]
            self.assertEqual([s.config.port for s in servers], [8080, 8081])


if __name__ == "__main__":
    unittest.main()
