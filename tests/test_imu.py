import math
import unittest
from unittest.mock import patch

import sdl2
from fastapi.testclient import TestClient

from dualshock_api import DualShockService, OrientationFilter
from dualshock_api.dualshock import SONY_VENDOR_ID
from dualshock_api.http_api import create_http_app
from dualshock_api.ws_api import create_ws_app
from tests.test_dualshock import FakeSDL


class OrientationTests(unittest.TestCase):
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

    def test_flat_resting_pose_and_unit_quaternion(self) -> None:
        imu = OrientationFilter(beta=0.2)
        t = 0.0
        for _ in range(50):
            t += 0.01
            ori = imu.update(0.0, 0.0, 0.0, 0.0, 9.81, 0.0, now=t)
        self.assertAlmostEqual(ori.pitch, 0.0, places=2)
        self.assertAlmostEqual(ori.roll, 0.0, places=2)
        self.assertAlmostEqual(ori.yaw, 0.0, places=2)
        norm = math.sqrt(ori.qw**2 + ori.qx**2 + ori.qy**2 + ori.qz**2)
        self.assertAlmostEqual(norm, 1.0, places=5)

    def test_gyro_yaw_integration_and_reset(self) -> None:
        imu = OrientationFilter(beta=0.05)
        t = 0.0
        rate = math.pi / 2.0
        for _ in range(100):
            t += 0.01
            ori = imu.update(0.0, rate, 0.0, 0.0, 9.81, 0.0, now=t)
        self.assertGreater(abs(ori.yaw), 70.0)

        imu.reset()
        self.assertIsNone(imu.current)
        ori_after = imu.update(0.0, 0.0, 0.0, 0.0, 9.81, 0.0, now=t + 0.01)
        self.assertAlmostEqual(ori_after.yaw, 0.0, places=2)

    def test_http_and_ws_orientation_endpoints(self) -> None:
        fake = self._make_fake_sdl()
        with patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()):
            service = DualShockService()
            http_client = TestClient(create_http_app(service))
            http_client.post("/controller/connect", json={})

            self.assertEqual(
                http_client.get("/controller/orientation").json(), {"orientation": None}
            )

            http_client.put("/controller/sensors/gyro", json={"enabled": True})
            http_client.put("/controller/sensors/accel", json={"enabled": True})

            ori_resp = http_client.get("/controller/orientation")
            self.assertEqual(ori_resp.status_code, 200)
            ori = ori_resp.json()["orientation"]
            self.assertIsNotNone(ori)
            self.assertIn("pitch", ori)
            self.assertIn("roll", ori)
            self.assertIn("yaw", ori)
            self.assertIn("qw", ori)

            state = http_client.get("/controller/state").json()
            self.assertIsNotNone(state["orientation"])

            reset_resp = http_client.post("/controller/orientation/reset")
            self.assertEqual(reset_resp.status_code, 200)
            self.assertEqual(reset_resp.json(), {"ok": True})

            ws_client = TestClient(create_ws_app(service))
            with ws_client.websocket_connect("/ws") as ws:
                ws.send_json({"id": 1, "action": "get_orientation"})
                msg = ws.receive_json()
                self.assertTrue(msg["ok"])
                self.assertIn("pitch", msg["data"])

                ws.send_json({"id": 2, "action": "reset_orientation"})
                msg2 = ws.receive_json()
                self.assertTrue(msg2["ok"])
                self.assertEqual(msg2["data"], {"ok": True})


if __name__ == "__main__":
    unittest.main()
