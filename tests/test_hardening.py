import io
import math
import threading
import time
import unittest
from contextlib import redirect_stderr
from unittest.mock import patch

import sdl2
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from dualshock_api import DualShock, DualShockNotFoundError, DualShockService
from dualshock_api.cli import create_app, main, run_server
from dualshock_api.dualshock import SONY_VENDOR_ID
from dualshock_api.http_api import create_http_app
from dualshock_api.ws_api import create_ws_app
from tests.test_dualshock import FakeSDL


class HardeningTests(unittest.TestCase):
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

    def test_finite_float_and_bounds_validation(self) -> None:
        fake = self._make_fake_sdl()
        with patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()):
            with self.assertRaises(ValueError):
                DualShock(deadzone=float("nan"), auto_connect=False)
            with self.assertRaises(ValueError):
                DualShock(deadzone=float("inf"), auto_connect=False)

            with DualShock() as ds:
                with self.assertRaises(ValueError):
                    ds.deadzone = float("nan")
                with self.assertRaises(ValueError):
                    ds.rumble(float("nan"), 0.5)
                with self.assertRaises(ValueError):
                    ds.rumble(0.5, float("inf"))
                with self.assertRaises(ValueError):
                    ds.player_index = -2
                with self.assertRaises(ValueError):
                    ds.connect(-1)

                self.assertTrue(ds.rumble(0.5, 0.5, 999_999))
                self.assertEqual(fake.rumble_calls[-1][2], 60_000)

            with self.assertRaises(ValueError):
                DualShock.wait_for_controller(poll_interval=0.0)
            with self.assertRaises(ValueError):
                DualShock.wait_for_controller(timeout=-1.0)
            with self.assertRaises(ValueError):
                DualShock.wait_for_controller(timeout=math.nan)

    def test_connect_closes_handle_on_setup_failure(self) -> None:
        fake = self._make_fake_sdl()
        patches = fake.build_patches()
        patches["SDL_GameControllerGetNumTouchpads"] = lambda _h: (_ for _ in ()).throw(
            RuntimeError("setup boom")
        )
        with patch.multiple("dualshock_api.dualshock.sdl2", **patches):
            ds = DualShock(auto_connect=False)
            with self.assertRaises(RuntimeError):
                ds.connect()
            self.assertTrue(fake.closed)
            self.assertFalse(ds.is_connected)

    def test_service_wait_semaphore_caps_concurrent_waiters(self) -> None:
        fake = FakeSDL([])
        service = DualShockService(max_waiters=1)
        started = threading.Event()
        errors: list[Exception] = []

        with patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()):

            def waiter() -> None:
                started.set()
                try:
                    service.wait_for_controller(timeout=0.15, poll_interval=0.02)
                except DualShockNotFoundError as exc:
                    errors.append(exc)

            t = threading.Thread(target=waiter)
            t.start()
            started.wait(timeout=1.0)
            time.sleep(0.01)

            with self.assertRaises(ValueError):
                service.wait_for_controller(timeout=0.05, poll_interval=0.01)

            t.join(timeout=1.0)

    def test_http_health_and_negative_touchpad(self) -> None:
        fake = self._make_fake_sdl()
        with patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()):
            client = TestClient(create_http_app(DualShockService()))
            h1 = client.get("/health")
            self.assertEqual(h1.status_code, 200)
            self.assertEqual(h1.json(), {"status": "ok", "connected": False})

            client.post("/controller/connect", json={})
            h2 = client.get("/health")
            self.assertEqual(h2.json(), {"status": "ok", "connected": True})

            bad_tp = client.get("/controller/touchpad", params={"touchpad": -1})
            self.assertEqual(bad_tp.status_code, 400)

    def test_ws_oversized_frame_and_connection_limit(self) -> None:
        fake = self._make_fake_sdl()
        with patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()):
            app = create_ws_app(
                DualShockService(), max_connections=1, max_message_bytes=128
            )
            client = TestClient(app)

            with client.websocket_connect("/ws") as ws:
                ws.send_text("{" + " " * 200 + "}")
                resp = ws.receive_json()
                self.assertFalse(resp["ok"])
                self.assertEqual(resp["error"]["code"], "invalid_request")

                with (
                    self.assertRaises(WebSocketDisconnect),
                    client.websocket_connect("/ws"),
                ):
                    pass

    def test_cli_validation_and_error_exit(self) -> None:
        with self.assertRaises(ValueError):
            run_server(mode="http", port=0)
        with self.assertRaises(ValueError):
            run_server(mode="http", port=70000)
        with self.assertRaises(ValueError):
            run_server(mode="http", deadzone=1.0)
        with self.assertRaises(ValueError):
            run_server(mode="ws", max_ws_connections=0)

        err = io.StringIO()
        with redirect_stderr(err):
            rc = main(["serve", "--mode", "http", "--port", "99999"])
        self.assertEqual(rc, 1)
        self.assertIn("port must be between 1 and 65535", err.getvalue())

    def test_cors_middleware_optional(self) -> None:
        fake = self._make_fake_sdl()
        with patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()):
            app = create_app(
                "http", DualShockService(), cors_origins=["http://localhost:3000"]
            )
            client = TestClient(app)
            resp = client.get("/health", headers={"Origin": "http://localhost:3000"})
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(
                resp.headers.get("access-control-allow-origin"), "http://localhost:3000"
            )

    def test_maximal_polling_hidapi_hints_and_sensor_rates(self) -> None:
        hints_set: dict[bytes, bytes] = {}

        def record_hint(name: bytes, value: bytes) -> int:
            hints_set[name] = value
            return 1

        fake = self._make_fake_sdl()
        patches = fake.build_patches()
        patches["SDL_WasInit"] = lambda _flags: 0
        patches["SDL_InitSubSystem"] = lambda _flags: 0
        patches["SDL_SetHint"] = record_hint

        with patch.multiple("dualshock_api.dualshock.sdl2", **patches):
            DualShock._ensure_sdl_initialized()
            self.assertEqual(hints_set.get(sdl2.SDL_HINT_JOYSTICK_HIDAPI), b"1")
            self.assertEqual(hints_set.get(sdl2.SDL_HINT_JOYSTICK_HIDAPI_PS4), b"1")
            self.assertEqual(
                hints_set.get(sdl2.SDL_HINT_JOYSTICK_HIDAPI_PS4_RUMBLE), b"1"
            )
            self.assertEqual(
                hints_set.get(b"SDL_JOYSTICK_HIDAPI_PS4_REPORT_INTERVAL"), b"1"
            )
            self.assertEqual(
                hints_set.get(sdl2.SDL_HINT_JOYSTICK_HIDAPI_PS5_RUMBLE), b"1"
            )
            self.assertEqual(hints_set.get(sdl2.SDL_HINT_JOYSTICK_THREAD), b"1")

            self.assertEqual(DualShock.set_report_interval_ms(1), 1)
            with self.assertRaises(ValueError):
                DualShock.set_report_interval_ms(0)
            with self.assertRaises(ValueError):
                DualShock.set_report_interval_ms(256)

            with DualShock() as ds:
                self.assertEqual(ds.gyro_rate_hz, 1000.0)
                self.assertEqual(ds.accel_rate_hz, 1000.0)

    def test_hardware_metadata_and_connection_type(self) -> None:
        fake = self._make_fake_sdl()
        fake.power_level = sdl2.SDL_JOYSTICK_POWER_WIRED
        with patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()):
            service = DualShockService()
            http_client = TestClient(create_http_app(service))
            http_client.post("/controller/connect", json={})

            hw = http_client.get("/controller/hardware").json()
            self.assertEqual(hw["vendor_id"], SONY_VENDOR_ID)
            self.assertEqual(hw["product_id"], 0x09CC)
            self.assertEqual(hw["firmware_version"], 0x0210)
            self.assertEqual(hw["product_version"], 0x0100)
            self.assertEqual(hw["connection_type"], "usb")

            fake.power_level = sdl2.SDL_JOYSTICK_POWER_FULL
            ws_client = TestClient(create_ws_app(service))
            with ws_client.websocket_connect("/ws") as ws:
                ws.send_json({"id": 1, "action": "get_hardware"})
                msg = ws.receive_json()
                self.assertTrue(msg["ok"])
                self.assertEqual(msg["data"]["connection_type"], "bluetooth")


if __name__ == "__main__":
    unittest.main()
