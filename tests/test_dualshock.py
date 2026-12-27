import ctypes
import unittest
from unittest.mock import MagicMock, patch

import sdl2

from dualshock_api import (
    Axis,
    Button,
    ControllerType,
    DualShock,
    DualShockConnectionError,
    DualShockNotFoundError,
    PowerLevel,
)
from dualshock_api.dualshock import SONY_VENDOR_ID


class FakeSDL:
    def __init__(self, devices: list[dict]) -> None:
        self.devices = devices
        self.buttons: dict[int, int] = {}
        self.axes: dict[int, int] = {}
        self.attached = True
        self.led_calls: list[tuple[int, int, int]] = []
        self.rumble_calls: list[tuple[int, int, int]] = []
        self.sensors_enabled: set[int] = set()
        self.gyro_data = (0.1, 0.2, 0.3)
        self.accel_data = (0.0, 9.81, 0.0)
        self.touchpad_fingers: list[tuple[int, float, float, float]] = [
            (1, 0.25, 0.75, 1.0),
            (0, 0.0, 0.0, 0.0),
        ]
        self.power_level = sdl2.SDL_JOYSTICK_POWER_FULL
        self.player_index = 0
        self.closed = False
        self.handle = object()

    def build_patches(self) -> dict[str, object]:
        def num_joysticks() -> int:
            return len(self.devices)

        def is_game_controller(idx: int) -> int:
            return 1 if self.devices[idx].get("is_controller", True) else 0

        def type_for_index(idx: int) -> int:
            return self.devices[idx].get("sdl_type", sdl2.SDL_CONTROLLER_TYPE_UNKNOWN)

        def name_for_index(idx: int) -> bytes:
            return self.devices[idx]["name"].encode("utf-8")

        def path_for_index(idx: int) -> bytes | None:
            path = self.devices[idx].get("path")
            return path.encode("utf-8") if path else None

        def vendor_for_index(idx: int) -> int:
            return self.devices[idx].get("vid", 0)

        def product_for_index(idx: int) -> int:
            return self.devices[idx].get("pid", 0)

        def open_controller(idx: int) -> object:
            self.closed = False
            self.opened_index = idx
            return self.handle

        def close_controller(_handle: object) -> None:
            self.closed = True

        def get_attached(_handle: object) -> int:
            return 1 if self.attached else 0

        def get_button(_handle: object, btn: int) -> int:
            return self.buttons.get(btn, 0)

        def get_axis(_handle: object, axis: int) -> int:
            return self.axes.get(axis, 0)

        def set_led(_handle: object, r: int, g: int, b: int) -> int:
            self.led_calls.append((r, g, b))
            return 0

        def rumble(_handle: object, low: int, high: int, duration: int) -> int:
            self.rumble_calls.append((low, high, duration))
            return 0

        def get_touchpad_finger(
            _handle: object,
            _touchpad: int,
            finger: int,
            state_ptr: object,
            x_ptr: object,
            y_ptr: object,
            p_ptr: object,
        ) -> int:
            s, x, y, p = self.touchpad_fingers[finger]
            state_ptr._obj.value = s
            x_ptr._obj.value = x
            y_ptr._obj.value = y
            p_ptr._obj.value = p
            return 0

        def set_sensor_enabled(_handle: object, sensor: int, enabled: int) -> int:
            if enabled:
                self.sensors_enabled.add(sensor)
            else:
                self.sensors_enabled.discard(sensor)
            return 0

        def is_sensor_enabled(_handle: object, sensor: int) -> int:
            return 1 if sensor in self.sensors_enabled else 0

        def get_sensor_data(
            _handle: object, sensor: int, data: ctypes.Array, count: int
        ) -> int:
            vals = self.gyro_data if sensor == sdl2.SDL_SENSOR_GYRO else self.accel_data
            for i in range(min(count, 3)):
                data[i] = vals[i]
            return 0

        def set_player_index(_handle: object, idx: int) -> None:
            self.player_index = idx

        return {
            "SDL_WasInit": MagicMock(
                return_value=sdl2.SDL_INIT_GAMECONTROLLER | sdl2.SDL_INIT_SENSOR
            ),
            "SDL_PumpEvents": MagicMock(),
            "SDL_GameControllerUpdate": MagicMock(),
            "SDL_NumJoysticks": num_joysticks,
            "SDL_IsGameController": is_game_controller,
            "SDL_GameControllerTypeForIndex": type_for_index,
            "SDL_GameControllerNameForIndex": name_for_index,
            "SDL_GameControllerPathForIndex": path_for_index,
            "SDL_JoystickGetDeviceVendor": vendor_for_index,
            "SDL_JoystickGetDeviceProduct": product_for_index,
            "SDL_GameControllerOpen": open_controller,
            "SDL_GameControllerClose": close_controller,
            "SDL_GameControllerGetAttached": get_attached,
            "SDL_GameControllerName": lambda _h: self.devices[self.opened_index][
                "name"
            ].encode("utf-8"),
            "SDL_GameControllerGetSerial": lambda _h: b"aa-bb-cc-dd",
            "SDL_GameControllerGetVendor": lambda _h: self.devices[
                self.opened_index
            ].get("vid", 0),
            "SDL_GameControllerGetProduct": lambda _h: self.devices[
                self.opened_index
            ].get("pid", 0),
            "SDL_GameControllerGetFirmwareVersion": lambda _h: 0x0210,
            "SDL_GameControllerGetProductVersion": lambda _h: 0x0100,
            "SDL_GameControllerGetType": lambda _h: self.devices[self.opened_index][
                "sdl_type"
            ],
            "SDL_GameControllerGetJoystick": lambda _h: object(),
            "SDL_JoystickCurrentPowerLevel": lambda _j: self.power_level,
            "SDL_GameControllerGetPlayerIndex": lambda _h: self.player_index,
            "SDL_GameControllerSetPlayerIndex": set_player_index,
            "SDL_GameControllerHasLED": lambda _h: 1,
            "SDL_GameControllerSetLED": set_led,
            "SDL_GameControllerHasRumble": lambda _h: 1,
            "SDL_GameControllerRumble": rumble,
            "SDL_GameControllerHasSensor": lambda _h, _s: 1,
            "SDL_GameControllerSetSensorEnabled": set_sensor_enabled,
            "SDL_GameControllerIsSensorEnabled": is_sensor_enabled,
            "SDL_GameControllerGetSensorData": get_sensor_data,
            "SDL_GameControllerGetSensorDataRate": lambda _h, _s: 1000.0,
            "SDL_GameControllerGetButton": get_button,
            "SDL_GameControllerGetAxis": get_axis,
            "SDL_GameControllerGetNumTouchpads": lambda _h: 1,
            "SDL_GameControllerGetNumTouchpadFingers": lambda _h, _t: len(
                self.touchpad_fingers
            ),
            "SDL_GameControllerGetTouchpadFinger": get_touchpad_finger,
        }


class DualShockTests(unittest.TestCase):
    def test_detect_filters_to_dualshock_devices(self) -> None:
        fake = FakeSDL(
            [
                {
                    "name": "Xbox Wireless Controller",
                    "sdl_type": sdl2.SDL_CONTROLLER_TYPE_XBOXONE,
                    "vid": 0x045E,
                    "pid": 0x02EA,
                },
                {
                    "name": "PS4 Controller",
                    "sdl_type": sdl2.SDL_CONTROLLER_TYPE_PS4,
                    "vid": SONY_VENDOR_ID,
                    "pid": 0x09CC,
                    "path": "/dev/hidraw7",
                },
                {
                    "name": "DualShock 3 Fallback",
                    "sdl_type": sdl2.SDL_CONTROLLER_TYPE_UNKNOWN,
                    "vid": SONY_VENDOR_ID,
                    "pid": 0x0268,
                },
                {
                    "name": "PS5 Controller",
                    "sdl_type": sdl2.SDL_CONTROLLER_TYPE_PS5,
                    "vid": SONY_VENDOR_ID,
                    "pid": 0x0CE6,
                },
            ]
        )

        with patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()):
            found = DualShock.detect()
            self.assertEqual(len(found), 2)
            self.assertEqual(found[0].device_index, 1)
            self.assertEqual(found[0].controller_type, ControllerType.PS4)
            self.assertEqual(found[0].path, "/dev/hidraw7")
            self.assertEqual(found[1].device_index, 2)
            self.assertEqual(found[1].controller_type, ControllerType.PS3)

            found_with_ps5 = DualShock.detect(include_dualsense=True)
            self.assertEqual(len(found_with_ps5), 3)
            self.assertEqual(found_with_ps5[2].controller_type, ControllerType.PS5)

    def test_connect_raises_when_not_found(self) -> None:
        fake = FakeSDL([])
        with patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()):
            self.assertFalse(DualShock.is_available())
            with self.assertRaises(DualShockNotFoundError):
                DualShock()

    def test_controller_api_inputs_outputs_and_state(self) -> None:
        fake = FakeSDL(
            [
                {
                    "name": "PS4 Controller",
                    "sdl_type": sdl2.SDL_CONTROLLER_TYPE_PS4,
                    "vid": SONY_VENDOR_ID,
                    "pid": 0x09CC,
                }
            ]
        )
        fake.buttons[int(Button.CROSS)] = 1
        fake.buttons[int(Button.L1)] = 1
        fake.axes[int(Axis.LEFT_X)] = 32767
        fake.axes[int(Axis.LEFT_Y)] = 100
        fake.axes[int(Axis.RIGHT_X)] = -32768
        fake.axes[int(Axis.L2)] = 16384
        fake.axes[int(Axis.R2)] = 32767

        with patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()):
            with DualShock(deadzone=0.1) as ds:
                self.assertTrue(ds.is_connected)
                self.assertEqual(ds.name, "PS4 Controller")
                self.assertEqual(ds.serial, "aa-bb-cc-dd")
                self.assertEqual(ds.controller_type, ControllerType.PS4)
                self.assertEqual(ds.battery_level, PowerLevel.FULL)

                ds.player_index = 2
                self.assertEqual(ds.player_index, 2)

                self.assertTrue(ds.get_button(Button.CROSS))
                self.assertFalse(ds.get_button(Button.CIRCLE))
                self.assertEqual(ds.left_stick, (1.0, 0.0))
                self.assertEqual(ds.right_stick, (-1.0, 0.0))
                self.assertAlmostEqual(ds.l2, 16384 / 32767.0)
                self.assertEqual(ds.r2, 1.0)

                self.assertTrue(ds.set_led(300, -5, 128))
                self.assertEqual(fake.led_calls[-1], (255, 0, 128))

                self.assertTrue(ds.rumble(0.5, 1.0, 250))
                self.assertEqual(fake.rumble_calls[-1], (32768, 65535, 250))
                self.assertTrue(ds.stop_rumble())
                self.assertEqual(fake.rumble_calls[-1], (0, 0, 0))

                self.assertIsNone(ds.get_gyro())
                self.assertTrue(ds.set_gyro_enabled(True))
                self.assertTrue(ds.set_accel_enabled(True))

                state = ds.read_state()
                self.assertTrue(state.buttons[Button.CROSS])
                self.assertTrue(state.buttons[Button.L1])
                self.assertEqual(len(state.touchpad), 2)
                self.assertTrue(state.touchpad[0].active)
                self.assertAlmostEqual(state.touchpad[0].x, 0.25)
                self.assertIsNotNone(state.gyro)
                assert state.gyro is not None
                self.assertAlmostEqual(state.gyro.z, 0.3, places=5)
                self.assertIsNotNone(state.accel)
                assert state.accel is not None
                self.assertAlmostEqual(state.accel.y, 9.81, places=5)

            self.assertTrue(fake.closed)
            with self.assertRaises(DualShockConnectionError):
                _ = ds.name

    def test_wait_for_controller_timeout(self) -> None:
        fake = FakeSDL([])
        with (
            patch.multiple("dualshock_api.dualshock.sdl2", **fake.build_patches()),
            self.assertRaises(DualShockNotFoundError),
        ):
            DualShock.wait_for_controller(timeout=0.02, poll_interval=0.005)

    def test_real_sdl_detect_smoke(self) -> None:
        result = DualShock.detect()
        self.assertIsInstance(result, list)


if __name__ == "__main__":
    unittest.main()
