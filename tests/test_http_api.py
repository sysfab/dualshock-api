import unittest
from unittest.mock import patch

import sdl2
from fastapi import FastAPI
from fastapi.testclient import TestClient

from dualshock_api.dualshock import SONY_VENDOR_ID
from dualshock_api.http_api import create_http_app, create_http_router
from dualshock_api.service import DualShockService
from dualshock_api.types import Axis, Button, DualShockError
from tests.test_dualshock import FakeSDL


def _make_devices() -> list[dict]:
    return [
        {
            "name": "PS4 Controller",
            "sdl_type": sdl2.SDL_CONTROLLER_TYPE_PS4,
            "vid": SONY_VENDOR_ID,
            "pid": 0x09CC,
            "path": "/dev/hidraw7",
        },
        {
            "name": "PS5 Controller",
            "sdl_type": sdl2.SDL_CONTROLLER_TYPE_PS5,
            "vid": SONY_VENDOR_ID,
            "pid": 0x0CE6,
            "path": "/dev/hidraw8",
        },
    ]


class HttpApiTests(unittest.TestCase):
    def test_discovery_endpoints(self) -> None:
        fake = FakeSDL(_make_devices())
        service = DualShockService()
        client = TestClient(create_http_app(service))

        with patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()):
            resp = client.get("/controllers")
            self.assertEqual(resp.status_code, 200)
            controllers = resp.json()["controllers"]
            self.assertEqual(len(controllers), 1)
            self.assertEqual(controllers[0]["controller_type"], "ps4")
            self.assertEqual(controllers[0]["path"], "/dev/hidraw7")

            resp_ps5 = client.get("/controllers", params={"include_dualsense": True})
            self.assertEqual(resp_ps5.status_code, 200)
            self.assertEqual(len(resp_ps5.json()["controllers"]), 2)

            avail = client.get("/controllers/available")
            self.assertEqual(avail.status_code, 200)
            self.assertEqual(avail.json(), {"available": True})

            wait_resp = client.post(
                "/controllers/wait",
                json={
                    "timeout": 0.1,
                    "poll_interval": 0.01,
                    "include_dualsense": False,
                },
            )
            self.assertEqual(wait_resp.status_code, 200)
            self.assertEqual(wait_resp.json()["name"], "PS4 Controller")

    def test_lifecycle_metadata_inputs_sensors_and_outputs(self) -> None:
        fake = FakeSDL(_make_devices())
        fake.buttons[int(Button.CROSS)] = 1
        fake.buttons[int(Button.R1)] = 1
        fake.axes[int(Axis.LEFT_X)] = 32767
        fake.axes[int(Axis.LEFT_Y)] = 100
        fake.axes[int(Axis.RIGHT_X)] = -32768
        fake.axes[int(Axis.L2)] = 16384
        fake.axes[int(Axis.R2)] = 32767

        service = DualShockService()
        client = TestClient(create_http_app(service))

        with patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()):
            status = client.get("/controller/status")
            self.assertEqual(status.status_code, 200)
            self.assertFalse(status.json()["connected"])

            connect = client.post(
                "/controller/connect",
                json={"device_index": 0, "deadzone": 0.1, "include_dualsense": False},
            )
            self.assertEqual(connect.status_code, 200)
            self.assertTrue(connect.json()["connected"])
            self.assertAlmostEqual(connect.json()["deadzone"], 0.1)

            dz_get = client.get("/controller/deadzone")
            self.assertEqual(dz_get.status_code, 200)
            self.assertAlmostEqual(dz_get.json()["deadzone"], 0.1)

            dz_put = client.put("/controller/deadzone", json={"deadzone": 0.15})
            self.assertEqual(dz_put.status_code, 200)
            self.assertAlmostEqual(dz_put.json()["deadzone"], 0.15)

            meta = client.get("/controller/metadata")
            self.assertEqual(meta.status_code, 200)
            self.assertEqual(meta.json()["name"], "PS4 Controller")
            self.assertEqual(meta.json()["serial"], "aa-bb-cc-dd")
            self.assertEqual(meta.json()["controller_type"], "ps4")
            self.assertEqual(meta.json()["battery_level"], "full")
            self.assertTrue(meta.json()["capabilities"]["led"])

            self.assertEqual(
                client.get("/controller/name").json(), {"name": "PS4 Controller"}
            )
            self.assertEqual(
                client.get("/controller/serial").json(), {"serial": "aa-bb-cc-dd"}
            )
            self.assertEqual(
                client.get("/controller/type").json(), {"controller_type": "ps4"}
            )
            self.assertEqual(
                client.get("/controller/battery").json(), {"battery_level": "full"}
            )
            self.assertEqual(
                client.get("/controller/player-index").json(), {"player_index": 0}
            )

            pi_put = client.put("/controller/player-index", json={"player_index": 3})
            self.assertEqual(pi_put.status_code, 200)
            self.assertEqual(pi_put.json(), {"player_index": 3})
            self.assertEqual(
                client.get("/controller/player-index").json(), {"player_index": 3}
            )

            caps = client.get("/controller/capabilities")
            self.assertEqual(caps.status_code, 200)
            self.assertEqual(
                caps.json(),
                {"led": True, "rumble": True, "gyro": True, "accel": True},
            )

            upd = client.post("/controller/update")
            self.assertEqual(upd.status_code, 200)
            self.assertEqual(upd.json(), {"ok": True})

            buttons = client.get("/controller/buttons", params={"refresh": False})
            self.assertEqual(buttons.status_code, 200)
            self.assertTrue(buttons.json()["cross"])
            self.assertTrue(buttons.json()["r1"])
            self.assertFalse(buttons.json()["circle"])

            btn = client.get("/controller/buttons/cross")
            self.assertEqual(btn.status_code, 200)
            self.assertEqual(btn.json(), {"button": "cross", "pressed": True})

            axes_dz = client.get("/controller/axes", params={"apply_deadzone": True})
            self.assertEqual(axes_dz.status_code, 200)
            self.assertAlmostEqual(axes_dz.json()["left_x"], 1.0)
            self.assertEqual(axes_dz.json()["left_y"], 0.0)

            axes_raw = client.get("/controller/axes", params={"apply_deadzone": False})
            self.assertEqual(axes_raw.status_code, 200)
            self.assertGreater(axes_raw.json()["left_y"], 0.0)

            axis = client.get("/controller/axes/right_x")
            self.assertEqual(axis.status_code, 200)
            self.assertEqual(axis.json()["axis"], "right_x")
            self.assertAlmostEqual(axis.json()["value"], -1.0)

            sticks = client.get("/controller/sticks")
            self.assertEqual(sticks.status_code, 200)
            self.assertEqual(sticks.json()["left"], {"x": 1.0, "y": 0.0})
            self.assertEqual(sticks.json()["right"], {"x": -1.0, "y": 0.0})

            triggers = client.get("/controller/triggers")
            self.assertEqual(triggers.status_code, 200)
            self.assertAlmostEqual(triggers.json()["l2"], 16384 / 32767.0)
            self.assertAlmostEqual(triggers.json()["r2"], 1.0)

            touchpad = client.get("/controller/touchpad", params={"touchpad": 0})
            self.assertEqual(touchpad.status_code, 200)
            self.assertEqual(touchpad.json()["touchpad"], 0)
            self.assertEqual(len(touchpad.json()["fingers"]), 2)
            self.assertTrue(touchpad.json()["fingers"][0]["active"])
            self.assertAlmostEqual(touchpad.json()["fingers"][0]["x"], 0.25)

            self.assertEqual(
                client.get("/controller/sensors/gyro").json(), {"gyro": None}
            )
            self.assertEqual(
                client.get("/controller/sensors/accel").json(), {"accel": None}
            )

            gyro_on = client.put("/controller/sensors/gyro", json={"enabled": True})
            self.assertEqual(gyro_on.status_code, 200)
            self.assertEqual(
                gyro_on.json(), {"sensor": "gyro", "enabled": True, "ok": True}
            )

            accel_on = client.put("/controller/sensors/accel", json={"enabled": True})
            self.assertEqual(accel_on.status_code, 200)
            self.assertEqual(
                accel_on.json(), {"sensor": "accel", "enabled": True, "ok": True}
            )

            gyro_val = client.get("/controller/sensors/gyro").json()["gyro"]
            self.assertAlmostEqual(gyro_val["z"], 0.3, places=5)
            accel_val = client.get("/controller/sensors/accel").json()["accel"]
            self.assertAlmostEqual(accel_val["y"], 9.81, places=5)

            state = client.get("/controller/state")
            self.assertEqual(state.status_code, 200)
            body = state.json()
            self.assertTrue(body["buttons"]["cross"])
            self.assertEqual(body["left_stick"], {"x": 1.0, "y": 0.0})
            self.assertAlmostEqual(body["r2"], 1.0)
            self.assertAlmostEqual(body["gyro"]["x"], 0.1, places=5)
            self.assertAlmostEqual(body["accel"]["y"], 9.81, places=5)

            led = client.put("/controller/led", json={"r": 300, "g": -5, "b": 128})
            self.assertEqual(led.status_code, 200)
            self.assertEqual(led.json(), {"r": 255, "g": 0, "b": 128, "ok": True})
            self.assertEqual(fake.led_calls[-1], (255, 0, 128))

            rumble = client.post(
                "/controller/rumble",
                json={"low_frequency": 0.5, "high_frequency": 1.0, "duration_ms": 250},
            )
            self.assertEqual(rumble.status_code, 200)
            self.assertEqual(
                rumble.json(),
                {
                    "low_frequency": 0.5,
                    "high_frequency": 1.0,
                    "duration_ms": 250,
                    "ok": True,
                },
            )
            self.assertEqual(fake.rumble_calls[-1], (32768, 65535, 250))

            stop = client.delete("/controller/rumble")
            self.assertEqual(stop.status_code, 200)
            self.assertEqual(stop.json(), {"ok": True})
            self.assertEqual(fake.rumble_calls[-1], (0, 0, 0))

            disconnect = client.post("/controller/disconnect")
            self.assertEqual(disconnect.status_code, 200)
            self.assertFalse(disconnect.json()["connected"])
            self.assertTrue(fake.closed)

    def test_error_status_codes_and_mounted_router(self) -> None:
        fake = FakeSDL([])
        service = DualShockService()
        app = FastAPI()
        app.include_router(create_http_router(service))
        client = TestClient(app)

        with patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()):
            self.assertEqual(
                client.get("/controllers/available").json(), {"available": False}
            )

            not_found_connect = client.post("/controller/connect")
            self.assertEqual(not_found_connect.status_code, 404)

            not_found_wait = client.post(
                "/controllers/wait",
                json={"timeout": 0.02, "poll_interval": 0.005},
            )
            self.assertEqual(not_found_wait.status_code, 404)

            not_connected = client.get("/controller/name")
            self.assertEqual(not_connected.status_code, 409)

            bad_button = client.get("/controller/buttons/not_a_button")
            self.assertEqual(bad_button.status_code, 400)

            bad_axis = client.get("/controller/axes/not_an_axis")
            self.assertEqual(bad_axis.status_code, 400)

            bad_deadzone = client.put("/controller/deadzone", json={"deadzone": 1.5})
            self.assertEqual(bad_deadzone.status_code, 400)

        with patch.object(
            service, "get_status", side_effect=DualShockError("sdl failure")
        ):
            server_err = client.get("/controller/status")
            self.assertEqual(server_err.status_code, 500)
            self.assertEqual(server_err.json()["detail"], "sdl failure")


if __name__ == "__main__":
    unittest.main()
