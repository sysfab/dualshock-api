import unittest
from unittest.mock import patch

import sdl2
from fastapi.testclient import TestClient

from dualshock_api.dualshock import SONY_VENDOR_ID
from dualshock_api.service import DualShockService
from dualshock_api.types import Axis, Button, DualShockError
from dualshock_api.ws_api import SUPPORTED_ACTIONS, create_ws_app
from tests.test_dualshock import FakeSDL


def _sample_devices() -> list[dict]:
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


class DualShockWebSocketTests(unittest.TestCase):
    def _rpc(self, ws, action: str, params: dict | None = None, req_id=None) -> dict:
        payload: dict = {"action": action}
        if params is not None:
            payload["params"] = params
        if req_id is not None:
            payload["id"] = req_id
        ws.send_json(payload)
        return ws.receive_json()

    def test_list_actions_and_default_app(self) -> None:
        app = create_ws_app()
        client = TestClient(app)
        with client.websocket_connect("/ws") as ws:
            resp = self._rpc(ws, "list_actions", req_id="req-1")
            self.assertEqual(resp["id"], "req-1")
            self.assertEqual(resp["action"], "list_actions")
            self.assertTrue(resp["ok"])
            self.assertEqual(resp["data"], sorted(SUPPORTED_ACTIONS))
            self.assertEqual(len(resp["data"]), 40)

            resp_no_id = self._rpc(ws, "list_actions")
            self.assertNotIn("id", resp_no_id)
            self.assertTrue(resp_no_id["ok"])

    def test_all_service_actions_end_to_end(self) -> None:
        fake = FakeSDL(_sample_devices())
        fake.buttons[int(Button.CROSS)] = 1
        fake.buttons[int(Button.R1)] = 1
        fake.axes[int(Axis.LEFT_X)] = 32767
        fake.axes[int(Axis.LEFT_Y)] = 100
        fake.axes[int(Axis.RIGHT_X)] = -32768
        fake.axes[int(Axis.L2)] = 16384
        fake.axes[int(Axis.R2)] = 32767

        with patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()):
            service = DualShockService()
            client = TestClient(create_ws_app(service))
            with client.websocket_connect("/ws") as ws:
                resp = self._rpc(ws, "detect", req_id=1)
                self.assertTrue(resp["ok"])
                self.assertEqual(len(resp["data"]), 1)
                self.assertEqual(resp["data"][0]["controller_type"], "ps4")

                resp = self._rpc(ws, "detect", {"include_dualsense": True}, req_id=2)
                self.assertTrue(resp["ok"])
                self.assertEqual(len(resp["data"]), 2)

                resp = self._rpc(ws, "is_available")
                self.assertTrue(resp["ok"])
                self.assertTrue(resp["data"])

                resp = self._rpc(
                    ws,
                    "wait_for_controller",
                    {"timeout": 0.1, "poll_interval": 0.01, "include_dualsense": False},
                )
                self.assertTrue(resp["ok"])
                self.assertEqual(resp["data"]["name"], "PS4 Controller")

                resp = self._rpc(ws, "get_status")
                self.assertTrue(resp["ok"])
                self.assertFalse(resp["data"]["connected"])

                resp = self._rpc(
                    ws,
                    "connect",
                    {"device_index": 0, "deadzone": 0.1, "include_dualsense": False},
                )
                self.assertTrue(resp["ok"])
                self.assertTrue(resp["data"]["connected"])
                self.assertAlmostEqual(resp["data"]["deadzone"], 0.1)

                resp = self._rpc(ws, "get_deadzone")
                self.assertTrue(resp["ok"])
                self.assertAlmostEqual(resp["data"], 0.1)

                resp = self._rpc(ws, "set_deadzone", {"deadzone": 0.15})
                self.assertTrue(resp["ok"])
                self.assertAlmostEqual(resp["data"], 0.15)

                resp = self._rpc(ws, "get_metadata")
                self.assertTrue(resp["ok"])
                self.assertEqual(resp["data"]["name"], "PS4 Controller")
                self.assertEqual(resp["data"]["serial"], "aa-bb-cc-dd")
                self.assertEqual(resp["data"]["controller_type"], "ps4")
                self.assertEqual(resp["data"]["battery_level"], "full")

                self.assertEqual(self._rpc(ws, "get_name")["data"], "PS4 Controller")
                self.assertEqual(self._rpc(ws, "get_serial")["data"], "aa-bb-cc-dd")
                self.assertEqual(self._rpc(ws, "get_controller_type")["data"], "ps4")
                self.assertEqual(self._rpc(ws, "get_battery_level")["data"], "full")

                self.assertEqual(self._rpc(ws, "get_player_index")["data"], 0)
                self.assertEqual(
                    self._rpc(ws, "set_player_index", {"player_index": 3})["data"], 3
                )
                self.assertEqual(self._rpc(ws, "get_player_index")["data"], 3)

                caps = self._rpc(ws, "get_capabilities")["data"]
                self.assertEqual(
                    caps, {"led": True, "rumble": True, "gyro": True, "accel": True}
                )

                resp = self._rpc(ws, "update")
                self.assertTrue(resp["ok"])
                self.assertIsNone(resp["data"])

                buttons = self._rpc(ws, "get_buttons", {"refresh": False})["data"]
                self.assertTrue(buttons["cross"])
                self.assertTrue(buttons["r1"])
                self.assertFalse(buttons["circle"])

                btn = self._rpc(ws, "get_button", {"button": "cross", "refresh": True})[
                    "data"
                ]
                self.assertEqual(btn, {"button": "cross", "pressed": True})

                axes = self._rpc(
                    ws, "get_axes", {"apply_deadzone": True, "refresh": True}
                )["data"]
                self.assertEqual(axes["left_x"], 1.0)
                self.assertEqual(axes["left_y"], 0.0)

                axes_raw = self._rpc(
                    ws, "get_axes", {"apply_deadzone": False, "refresh": False}
                )["data"]
                self.assertGreater(axes_raw["left_y"], 0.0)

                axis = self._rpc(
                    ws, "get_axis", {"axis": "right_x", "apply_deadzone": True}
                )["data"]
                self.assertEqual(axis, {"axis": "right_x", "value": -1.0})

                sticks = self._rpc(ws, "get_sticks")["data"]
                self.assertEqual(sticks["left"], {"x": 1.0, "y": 0.0})
                self.assertEqual(sticks["right"], {"x": -1.0, "y": 0.0})

                triggers = self._rpc(ws, "get_triggers")["data"]
                self.assertAlmostEqual(triggers["l2"], 16384 / 32767.0)
                self.assertEqual(triggers["r2"], 1.0)

                touchpad = self._rpc(ws, "get_touchpad", {"touchpad": 0})["data"]
                self.assertEqual(touchpad["touchpad"], 0)
                self.assertEqual(len(touchpad["fingers"]), 2)
                self.assertTrue(touchpad["fingers"][0]["active"])
                self.assertAlmostEqual(touchpad["fingers"][0]["x"], 0.25)

                self.assertIsNone(self._rpc(ws, "get_gyro")["data"])
                self.assertIsNone(self._rpc(ws, "get_accel")["data"])

                gyro_en = self._rpc(ws, "set_gyro_enabled", {"enabled": True})["data"]
                self.assertEqual(
                    gyro_en, {"sensor": "gyro", "enabled": True, "ok": True}
                )
                accel_en = self._rpc(ws, "set_accel_enabled", {"enabled": True})["data"]
                self.assertEqual(
                    accel_en, {"sensor": "accel", "enabled": True, "ok": True}
                )

                gyro = self._rpc(ws, "get_gyro")["data"]
                self.assertAlmostEqual(gyro["z"], 0.3, places=5)
                accel = self._rpc(ws, "get_accel")["data"]
                self.assertAlmostEqual(accel["y"], 9.81, places=5)

                state = self._rpc(ws, "read_state")["data"]
                self.assertTrue(state["buttons"]["cross"])
                self.assertEqual(state["left_stick"], {"x": 1.0, "y": 0.0})
                self.assertIsNotNone(state["gyro"])
                self.assertIsNotNone(state["accel"])

                led = self._rpc(ws, "set_led", {"r": 10, "g": 20, "b": 30})["data"]
                self.assertEqual(led, {"r": 10, "g": 20, "b": 30, "ok": True})
                self.assertEqual(fake.led_calls[-1], (10, 20, 30))

                rumble = self._rpc(
                    ws,
                    "rumble",
                    {"low_frequency": 0.5, "high_frequency": 1.0, "duration_ms": 250},
                )["data"]
                self.assertEqual(
                    rumble,
                    {
                        "low_frequency": 0.5,
                        "high_frequency": 1.0,
                        "duration_ms": 250,
                        "ok": True,
                    },
                )
                self.assertEqual(fake.rumble_calls[-1], (32768, 65535, 250))

                stop = self._rpc(ws, "stop_rumble")["data"]
                self.assertEqual(stop, {"ok": True})
                self.assertEqual(fake.rumble_calls[-1], (0, 0, 0))

                disc = self._rpc(ws, "disconnect")["data"]
                self.assertFalse(disc["connected"])
                self.assertTrue(fake.closed)

    def test_error_codes_and_validation(self) -> None:
        fake = FakeSDL([])
        with patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()):
            service = DualShockService()
            client = TestClient(create_ws_app(service))
            with client.websocket_connect("/ws") as ws:
                ws.send_text("{bad json")
                resp = ws.receive_json()
                self.assertFalse(resp["ok"])
                self.assertEqual(resp["error"]["code"], "invalid_request")

                ws.send_json(["not", "an", "object"])
                resp = ws.receive_json()
                self.assertFalse(resp["ok"])
                self.assertEqual(resp["error"]["code"], "invalid_request")

                ws.send_json({"id": 9, "action": ""})
                resp = ws.receive_json()
                self.assertFalse(resp["ok"])
                self.assertEqual(resp["id"], 9)
                self.assertEqual(resp["error"]["code"], "invalid_request")

                ws.send_json({"id": 10, "action": "get_status", "params": "invalid"})
                resp = ws.receive_json()
                self.assertFalse(resp["ok"])
                self.assertEqual(resp["id"], 10)
                self.assertEqual(resp["action"], "get_status")
                self.assertEqual(resp["error"]["code"], "invalid_request")

                resp = self._rpc(ws, "nonexistent_action", req_id=11)
                self.assertFalse(resp["ok"])
                self.assertEqual(resp["id"], 11)
                self.assertEqual(resp["error"]["code"], "invalid_request")

                resp = self._rpc(ws, "connect", req_id=12)
                self.assertFalse(resp["ok"])
                self.assertEqual(resp["error"]["code"], "not_found")

                resp = self._rpc(
                    ws,
                    "wait_for_controller",
                    {"timeout": 0.02, "poll_interval": 0.005},
                    req_id=13,
                )
                self.assertFalse(resp["ok"])
                self.assertEqual(resp["error"]["code"], "not_found")

                resp = self._rpc(ws, "get_name", req_id=14)
                self.assertFalse(resp["ok"])
                self.assertEqual(resp["error"]["code"], "not_connected")

                resp = self._rpc(ws, "get_button", {"button": "not_a_button"})
                self.assertFalse(resp["ok"])
                self.assertEqual(resp["error"]["code"], "invalid_request")

                resp = self._rpc(ws, "get_axis", {"axis": "not_an_axis"})
                self.assertFalse(resp["ok"])
                self.assertEqual(resp["error"]["code"], "invalid_request")

                resp = self._rpc(ws, "set_deadzone", {"deadzone": 1.5})
                self.assertFalse(resp["ok"])
                self.assertEqual(resp["error"]["code"], "invalid_request")

                resp = self._rpc(ws, "set_led", {"r": True, "g": 0, "b": 0})
                self.assertFalse(resp["ok"])
                self.assertEqual(resp["error"]["code"], "invalid_request")

                resp = self._rpc(ws, "subscribe", {"hz": 0})
                self.assertFalse(resp["ok"])
                self.assertEqual(resp["error"]["code"], "invalid_request")

                resp = self._rpc(ws, "subscribe", {"hz": 1001})
                self.assertFalse(resp["ok"])
                self.assertEqual(resp["error"]["code"], "invalid_request")

                with patch.object(
                    service, "get_status", side_effect=DualShockError("boom")
                ):
                    resp = self._rpc(ws, "get_status", req_id=15)
                    self.assertFalse(resp["ok"])
                    self.assertEqual(resp["id"], 15)
                    self.assertEqual(resp["error"]["code"], "dualshock_error")
                    self.assertEqual(resp["error"]["message"], "boom")

    def test_subscribe_and_unsubscribe_streaming(self) -> None:
        fake = FakeSDL(_sample_devices())
        fake.buttons[int(Button.TRIANGLE)] = 1

        with patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()):
            service = DualShockService()
            client = TestClient(create_ws_app(service))
            with client.websocket_connect("/ws") as ws:
                self.assertTrue(self._rpc(ws, "connect")["ok"])

                sub_resp = self._rpc(ws, "subscribe", {"hz": 120.0}, req_id="sub-1")
                self.assertTrue(sub_resp["ok"])
                self.assertEqual(sub_resp["id"], "sub-1")
                self.assertEqual(sub_resp["data"], {"subscribed": True, "hz": 120.0})

                event1 = ws.receive_json()
                self.assertEqual(event1["event"], "state")
                self.assertTrue(event1["data"]["buttons"]["triangle"])

                event2 = ws.receive_json()
                self.assertEqual(event2["event"], "state")

                ws.send_json({"id": "unsub-1", "action": "unsubscribe"})
                unsub_resp = None
                for _ in range(10):
                    msg = ws.receive_json()
                    if msg.get("action") == "unsubscribe":
                        unsub_resp = msg
                        break
                    self.assertEqual(msg["event"], "state")
                self.assertIsNotNone(unsub_resp)
                assert unsub_resp is not None
                self.assertTrue(unsub_resp["ok"])
                self.assertEqual(unsub_resp["id"], "unsub-1")
                self.assertEqual(unsub_resp["data"], {"subscribed": False})

                status_resp = self._rpc(ws, "get_status", req_id="after-unsub")
                self.assertEqual(status_resp["id"], "after-unsub")
                self.assertTrue(status_resp["ok"])

    def test_subscribe_when_disconnected_emits_error_and_stops(self) -> None:
        fake = FakeSDL(_sample_devices())
        with patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()):
            service = DualShockService()
            client = TestClient(create_ws_app(service))
            with client.websocket_connect("/ws") as ws:
                sub_resp = self._rpc(ws, "subscribe", {"hz": 60.0}, req_id="sub-disc")
                self.assertTrue(sub_resp["ok"])

                err_event = ws.receive_json()
                self.assertEqual(err_event["event"], "error")
                self.assertEqual(err_event["error"]["code"], "not_connected")

    def test_event_driven_subscription(self) -> None:
        fake = FakeSDL(_sample_devices())
        fake.touchpad_fingers = [(0, 0.0, 0.0, 0.0), (0, 0.0, 0.0, 0.0)]

        with patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()):
            service = DualShockService()
            client = TestClient(create_ws_app(service))
            with client.websocket_connect("/ws") as ws:
                self.assertTrue(self._rpc(ws, "connect")["ok"])

                sub = self._rpc(
                    ws,
                    "subscribe_events",
                    {"hz": 200.0, "include_axes": True, "axis_threshold": 0.1},
                    req_id="ev-1",
                )
                self.assertTrue(sub["ok"])
                self.assertEqual(sub["data"]["subscribed_events"], True)

                conn_ev = ws.receive_json()
                self.assertEqual(conn_ev["event"], "connected")

                fake.buttons[int(Button.CROSS)] = 1
                btn_down = ws.receive_json()
                self.assertEqual(
                    btn_down, {"event": "button_down", "data": {"button": "cross"}}
                )

                fake.buttons[int(Button.CROSS)] = 0
                btn_up = ws.receive_json()
                self.assertEqual(
                    btn_up, {"event": "button_up", "data": {"button": "cross"}}
                )

                fake.touchpad_fingers = [(1, 0.5, 0.5, 1.0), (0, 0.0, 0.0, 0.0)]
                t_down = ws.receive_json()
                self.assertEqual(t_down["event"], "touch_down")
                self.assertEqual(t_down["data"]["finger"], 0)

                fake.axes[int(Axis.LEFT_X)] = 32767
                ax_ev = ws.receive_json()
                self.assertEqual(ax_ev["event"], "axis_change")
                self.assertEqual(ax_ev["data"]["axis"], "left_x")

                fake.attached = False
                disc_ev = ws.receive_json()
                self.assertEqual(disc_ev["event"], "disconnected")

                ws.send_json({"id": "ev-2", "action": "unsubscribe_events"})
                unsub = ws.receive_json()
                while "event" in unsub:
                    unsub = ws.receive_json()
                self.assertTrue(unsub["ok"])
                self.assertEqual(unsub["data"], {"subscribed_events": False})

                status_resp = self._rpc(ws, "get_status", req_id="still-alive")
                self.assertEqual(status_resp["id"], "still-alive")
                self.assertTrue(status_resp["ok"])

    def test_disconnect_while_subscribed_cleans_up(self) -> None:
        fake = FakeSDL(_sample_devices())
        with patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()):
            service = DualShockService()
            client = TestClient(create_ws_app(service))
            with client.websocket_connect("/ws") as ws:
                self.assertTrue(self._rpc(ws, "connect")["ok"])
                self.assertTrue(self._rpc(ws, "subscribe", {"hz": 60.0})["ok"])
                event = ws.receive_json()
                self.assertEqual(event["event"], "state")


if __name__ == "__main__":
    unittest.main()
