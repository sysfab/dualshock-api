import ctypes
import math
import os
import time
from contextlib import suppress
from types import TracebackType
from typing import Any, Self

from ._sdl_loader import configure_sdl_dll_path

configure_sdl_dll_path()

import sdl2

from .imu import OrientationFilter
from .types import (
    Axis,
    Button,
    ConnectionType,
    ControllerInfo,
    ControllerState,
    ControllerType,
    DualShockConnectionError,
    DualShockError,
    DualShockNotFoundError,
    Orientation,
    PowerLevel,
    TouchpadFinger,
    Vector3,
)

SONY_VENDOR_ID = 0x054C

DUALSHOCK_PRODUCT_IDS: dict[int, ControllerType] = {
    0x0268: ControllerType.PS3,
    0x05C4: ControllerType.PS4,
    0x09CC: ControllerType.PS4,
    0x0BA0: ControllerType.PS4,
}

DUALSENSE_PRODUCT_IDS: dict[int, ControllerType] = {
    0x0CE6: ControllerType.PS5,
    0x0DF2: ControllerType.PS5,
}

SDL_TYPE_MAP: dict[int, ControllerType] = {
    sdl2.SDL_CONTROLLER_TYPE_PS3: ControllerType.PS3,
    sdl2.SDL_CONTROLLER_TYPE_PS4: ControllerType.PS4,
    sdl2.SDL_CONTROLLER_TYPE_PS5: ControllerType.PS5,
}

POWER_LEVEL_MAP: dict[int, PowerLevel] = {
    sdl2.SDL_JOYSTICK_POWER_UNKNOWN: PowerLevel.UNKNOWN,
    sdl2.SDL_JOYSTICK_POWER_EMPTY: PowerLevel.EMPTY,
    sdl2.SDL_JOYSTICK_POWER_LOW: PowerLevel.LOW,
    sdl2.SDL_JOYSTICK_POWER_MEDIUM: PowerLevel.MEDIUM,
    sdl2.SDL_JOYSTICK_POWER_FULL: PowerLevel.FULL,
    sdl2.SDL_JOYSTICK_POWER_WIRED: PowerLevel.WIRED,
    sdl2.SDL_JOYSTICK_POWER_MAX: PowerLevel.MAX,
}

_SDL_SUBSYSTEMS = sdl2.SDL_INIT_GAMECONTROLLER | sdl2.SDL_INIT_SENSOR
_TRIGGER_AXES = frozenset({Axis.L2, Axis.R2})
_BUTTON_ITEMS: tuple[tuple[Button, int, str], ...] = tuple(
    (b, int(b), b.name.lower()) for b in Button
)
_AXIS_LEFT_X = int(Axis.LEFT_X)
_AXIS_LEFT_Y = int(Axis.LEFT_Y)
_AXIS_RIGHT_X = int(Axis.RIGHT_X)
_AXIS_RIGHT_Y = int(Axis.RIGHT_Y)
_AXIS_L2 = int(Axis.L2)
_AXIS_R2 = int(Axis.R2)
_INV_NEG = 1.0 / 32768.0
_INV_POS = 1.0 / 32767.0
_SENSOR_GYRO = sdl2.SDL_SENSOR_GYRO
_SENSOR_ACCEL = sdl2.SDL_SENSOR_ACCEL
_HINT_PS4_REPORT_INTERVAL = b"SDL_JOYSTICK_HIDAPI_PS4_REPORT_INTERVAL"
_DEFAULT_REPORT_INTERVAL_MS = 1


def _decode_sdl_str(raw: bytes | None) -> str | None:
    if not raw:
        return None
    return raw.decode("utf-8", errors="replace")


def _sdl_error() -> str:
    return _decode_sdl_str(sdl2.SDL_GetError()) or "unknown SDL error"


def _detect_linux_bus_type(path: str | None) -> ConnectionType | None:
    if not path:
        return None
    name = os.path.basename(path)
    if path.startswith("/dev/hidraw"):
        uevent = f"/sys/class/hidraw/{name}/device/uevent"
        try:
            with open(uevent, encoding="utf-8") as fh:
                for line in fh:
                    if line.startswith("HID_ID="):
                        bus = line.split("=", 1)[1].split(":", 1)[0].strip().lower()
                        if bus == "0003":
                            return ConnectionType.USB
                        if bus == "0005":
                            return ConnectionType.BLUETOOTH
        except OSError:
            return None
    elif path.startswith("/dev/input/event"):
        bustype = f"/sys/class/input/{name}/device/id/bustype"
        try:
            with open(bustype, encoding="utf-8") as fh:
                bus = fh.read().strip().lower()
                if bus == "0003":
                    return ConnectionType.USB
                if bus == "0005":
                    return ConnectionType.BLUETOOTH
        except OSError:
            return None
    return None


def _norm_stick(raw: int, dz: float) -> float:
    val = raw * _INV_NEG if raw < 0 else raw * _INV_POS
    return 0.0 if -dz < val < dz else val


def _norm_trigger(raw: int, dz: float) -> float:
    if raw <= 0:
        return 0.0
    val = min(raw * _INV_POS, 1.0)
    return 0.0 if val < dz else val


class DualShock:
    def __init__(
        self,
        device_index: int | None = None,
        *,
        deadzone: float = 0.05,
        include_dualsense: bool = False,
        auto_connect: bool = True,
    ) -> None:
        if not math.isfinite(deadzone) or not 0.0 <= deadzone < 1.0:
            raise ValueError("deadzone must be a finite number in [0.0, 1.0)")

        self._handle: ctypes.c_void_p | None = None
        self._info: ControllerInfo | None = None
        self._deadzone = deadzone
        self._include_dualsense = include_dualsense

        self._sensor_buf = (ctypes.c_float * 3)()
        self._tp_state = ctypes.c_ubyte(0)
        self._tp_x = ctypes.c_float(0.0)
        self._tp_y = ctypes.c_float(0.0)
        self._tp_p = ctypes.c_float(0.0)
        self._tp_state_ref = ctypes.byref(self._tp_state)
        self._tp_x_ref = ctypes.byref(self._tp_x)
        self._tp_y_ref = ctypes.byref(self._tp_y)
        self._tp_p_ref = ctypes.byref(self._tp_p)

        self._num_touchpads = 0
        self._touchpad_finger_counts: tuple[int, ...] = ()
        self._gyro_enabled = False
        self._accel_enabled = False
        self._imu = OrientationFilter()

        if auto_connect:
            self.connect(device_index)

    @classmethod
    def _ensure_sdl_initialized(cls) -> None:
        if sdl2.SDL_WasInit(_SDL_SUBSYSTEMS) == _SDL_SUBSYSTEMS:
            return

        sdl2.SDL_SetHint(sdl2.SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS, b"1")
        sdl2.SDL_SetHint(sdl2.SDL_HINT_JOYSTICK_HIDAPI, b"1")
        sdl2.SDL_SetHint(sdl2.SDL_HINT_JOYSTICK_HIDAPI_PS4, b"1")
        sdl2.SDL_SetHint(sdl2.SDL_HINT_JOYSTICK_HIDAPI_PS4_RUMBLE, b"1")
        sdl2.SDL_SetHint(
            _HINT_PS4_REPORT_INTERVAL, str(_DEFAULT_REPORT_INTERVAL_MS).encode("ascii")
        )
        sdl2.SDL_SetHint(sdl2.SDL_HINT_JOYSTICK_HIDAPI_PS3, b"1")
        sdl2.SDL_SetHint(sdl2.SDL_HINT_JOYSTICK_HIDAPI_PS5, b"1")
        sdl2.SDL_SetHint(sdl2.SDL_HINT_JOYSTICK_HIDAPI_PS5_RUMBLE, b"1")
        sdl2.SDL_SetHint(sdl2.SDL_HINT_JOYSTICK_THREAD, b"1")

        if sdl2.SDL_InitSubSystem(_SDL_SUBSYSTEMS) < 0:
            raise DualShockError(f"Failed to initialize SDL2: {_sdl_error()}")

    @classmethod
    def set_report_interval_ms(cls, interval_ms: int = 1) -> int:
        if (
            isinstance(interval_ms, bool)
            or not isinstance(interval_ms, int)
            or not 1 <= interval_ms <= 255
        ):
            raise ValueError("interval_ms must be an integer in [1, 255]")
        sdl2.SDL_SetHint(_HINT_PS4_REPORT_INTERVAL, str(interval_ms).encode("ascii"))
        return interval_ms

    @classmethod
    def _classify_device(
        cls,
        device_index: int,
        *,
        include_dualsense: bool = False,
    ) -> ControllerType | None:
        sdl_type = sdl2.SDL_GameControllerTypeForIndex(device_index)
        mapped = SDL_TYPE_MAP.get(sdl_type)
        if mapped in (ControllerType.PS3, ControllerType.PS4):
            return mapped
        if include_dualsense and mapped == ControllerType.PS5:
            return mapped

        vendor_id = sdl2.SDL_JoystickGetDeviceVendor(device_index)
        product_id = sdl2.SDL_JoystickGetDeviceProduct(device_index)
        if vendor_id == SONY_VENDOR_ID:
            if product_id in DUALSHOCK_PRODUCT_IDS:
                return DUALSHOCK_PRODUCT_IDS[product_id]
            if include_dualsense and product_id in DUALSENSE_PRODUCT_IDS:
                return DUALSENSE_PRODUCT_IDS[product_id]

        return None

    @classmethod
    def detect(cls, *, include_dualsense: bool = False) -> list[ControllerInfo]:
        cls._ensure_sdl_initialized()
        sdl2.SDL_PumpEvents()
        sdl2.SDL_GameControllerUpdate()

        controllers: list[ControllerInfo] = []
        for idx in range(sdl2.SDL_NumJoysticks()):
            if not sdl2.SDL_IsGameController(idx):
                continue

            controller_type = cls._classify_device(
                idx,
                include_dualsense=include_dualsense,
            )
            if controller_type is None:
                continue

            name = (
                _decode_sdl_str(sdl2.SDL_GameControllerNameForIndex(idx))
                or "DualShock Controller"
            )
            path = _decode_sdl_str(sdl2.SDL_GameControllerPathForIndex(idx))
            vendor_id = int(sdl2.SDL_JoystickGetDeviceVendor(idx))
            product_id = int(sdl2.SDL_JoystickGetDeviceProduct(idx))

            controllers.append(
                ControllerInfo(
                    device_index=idx,
                    name=name,
                    controller_type=controller_type,
                    vendor_id=vendor_id,
                    product_id=product_id,
                    path=path,
                )
            )

        return controllers

    @classmethod
    def is_available(cls, *, include_dualsense: bool = False) -> bool:
        return bool(cls.detect(include_dualsense=include_dualsense))

    @classmethod
    def wait_for_controller(
        cls,
        timeout: float | None = None,
        *,
        poll_interval: float = 0.1,
        include_dualsense: bool = False,
    ) -> ControllerInfo:
        if not math.isfinite(poll_interval) or poll_interval < 0.001:
            raise ValueError("poll_interval must be a finite number >= 0.001")
        if timeout is not None and (not math.isfinite(timeout) or timeout < 0.0):
            raise ValueError("timeout must be a finite number >= 0")

        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            controllers = cls.detect(include_dualsense=include_dualsense)
            if controllers:
                return controllers[0]
            if deadline is not None and time.monotonic() >= deadline:
                raise DualShockNotFoundError(
                    "Timed out waiting for a DualShock controller"
                )
            time.sleep(poll_interval)

    def connect(self, device_index: int | None = None) -> None:
        if device_index is not None and (
            isinstance(device_index, bool) or device_index < 0
        ):
            raise ValueError("device_index must be a non-negative integer")

        if self._handle is not None:
            self.close()

        detected = self.detect(include_dualsense=self._include_dualsense)
        if device_index is None:
            if not detected:
                raise DualShockNotFoundError("No DualShock controller detected")
            target = detected[0]
        else:
            matches = [c for c in detected if c.device_index == device_index]
            if not matches:
                raise DualShockNotFoundError(
                    f"No DualShock controller found at device index {device_index}"
                )
            target = matches[0]

        handle = sdl2.SDL_GameControllerOpen(target.device_index)
        if not handle:
            raise DualShockConnectionError(
                f"Failed to open controller at index {target.device_index}: {_sdl_error()}"
            )

        try:
            num_touchpads = int(sdl2.SDL_GameControllerGetNumTouchpads(handle))
            finger_counts = tuple(
                int(sdl2.SDL_GameControllerGetNumTouchpadFingers(handle, tp))
                for tp in range(num_touchpads)
            )
            gyro_enabled = bool(
                sdl2.SDL_GameControllerIsSensorEnabled(handle, _SENSOR_GYRO)
            )
            accel_enabled = bool(
                sdl2.SDL_GameControllerIsSensorEnabled(handle, _SENSOR_ACCEL)
            )
        except Exception:
            sdl2.SDL_GameControllerClose(handle)
            raise

        self._handle = handle
        self._info = target
        self._num_touchpads = num_touchpads
        self._touchpad_finger_counts = finger_counts
        self._gyro_enabled = gyro_enabled
        self._accel_enabled = accel_enabled
        self._imu.reset()

    def close(self) -> None:
        handle = self._handle
        if handle is not None:
            self._handle = None
            self._info = None
            self._num_touchpads = 0
            self._touchpad_finger_counts = ()
            self._gyro_enabled = False
            self._accel_enabled = False
            self._imu.reset()
            sdl2.SDL_GameControllerClose(handle)

    def __del__(self) -> None:
        with suppress(Exception):
            if getattr(self, "_handle", None) is not None and sdl2 is not None:
                self.close()

    def __enter__(self) -> Self:
        if not self.is_connected:
            self.connect()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def _require_handle(self) -> ctypes.c_void_p:
        handle = self._handle
        if handle is None or not sdl2.SDL_GameControllerGetAttached(handle):
            raise DualShockConnectionError("DualShock controller is not connected")
        return handle

    @property
    def is_connected(self) -> bool:
        handle = self._handle
        return handle is not None and bool(sdl2.SDL_GameControllerGetAttached(handle))

    @property
    def info(self) -> ControllerInfo | None:
        return self._info

    @property
    def deadzone(self) -> float:
        return self._deadzone

    @deadzone.setter
    def deadzone(self, value: float) -> None:
        if not math.isfinite(value) or not 0.0 <= value < 1.0:
            raise ValueError("deadzone must be a finite number in [0.0, 1.0)")
        self._deadzone = value

    @property
    def name(self) -> str:
        handle = self._require_handle()
        return (
            _decode_sdl_str(sdl2.SDL_GameControllerName(handle))
            or "DualShock Controller"
        )

    @property
    def serial(self) -> str | None:
        handle = self._require_handle()
        return _decode_sdl_str(sdl2.SDL_GameControllerGetSerial(handle))

    @property
    def vendor_id(self) -> int:
        handle = self._require_handle()
        return int(sdl2.SDL_GameControllerGetVendor(handle))

    @property
    def product_id(self) -> int:
        handle = self._require_handle()
        return int(sdl2.SDL_GameControllerGetProduct(handle))

    @property
    def firmware_version(self) -> int:
        handle = self._require_handle()
        return int(sdl2.SDL_GameControllerGetFirmwareVersion(handle))

    @property
    def product_version(self) -> int:
        handle = self._require_handle()
        return int(sdl2.SDL_GameControllerGetProductVersion(handle))

    @property
    def connection_type(self) -> ConnectionType:
        self._require_handle()
        if self._info is not None:
            bus = _detect_linux_bus_type(self._info.path)
            if bus is not None:
                return bus
        level = self.battery_level
        if level == PowerLevel.WIRED:
            return ConnectionType.USB
        if level in (
            PowerLevel.EMPTY,
            PowerLevel.LOW,
            PowerLevel.MEDIUM,
            PowerLevel.FULL,
            PowerLevel.MAX,
        ):
            return ConnectionType.BLUETOOTH
        return ConnectionType.UNKNOWN

    @property
    def controller_type(self) -> ControllerType:
        handle = self._require_handle()
        sdl_type = sdl2.SDL_GameControllerGetType(handle)
        if sdl_type in SDL_TYPE_MAP:
            return SDL_TYPE_MAP[sdl_type]
        if self._info is not None:
            return self._info.controller_type
        return ControllerType.UNKNOWN

    @property
    def battery_level(self) -> PowerLevel:
        handle = self._require_handle()
        joystick = sdl2.SDL_GameControllerGetJoystick(handle)
        if not joystick:
            return PowerLevel.UNKNOWN
        level = sdl2.SDL_JoystickCurrentPowerLevel(joystick)
        return POWER_LEVEL_MAP.get(level, PowerLevel.UNKNOWN)

    @property
    def player_index(self) -> int:
        handle = self._require_handle()
        return int(sdl2.SDL_GameControllerGetPlayerIndex(handle))

    @player_index.setter
    def player_index(self, index: int) -> None:
        if isinstance(index, bool) or not isinstance(index, int) or index < -1:
            raise ValueError("player_index must be an integer >= -1")
        handle = self._require_handle()
        sdl2.SDL_GameControllerSetPlayerIndex(handle, index)

    @property
    def has_led(self) -> bool:
        handle = self._require_handle()
        return bool(sdl2.SDL_GameControllerHasLED(handle))

    @property
    def has_rumble(self) -> bool:
        handle = self._require_handle()
        return bool(sdl2.SDL_GameControllerHasRumble(handle))

    @property
    def has_gyro(self) -> bool:
        handle = self._require_handle()
        return bool(sdl2.SDL_GameControllerHasSensor(handle, _SENSOR_GYRO))

    @property
    def has_accel(self) -> bool:
        handle = self._require_handle()
        return bool(sdl2.SDL_GameControllerHasSensor(handle, _SENSOR_ACCEL))

    @property
    def gyro_rate_hz(self) -> float:
        handle = self._require_handle()
        return float(sdl2.SDL_GameControllerGetSensorDataRate(handle, _SENSOR_GYRO))

    @property
    def accel_rate_hz(self) -> float:
        handle = self._require_handle()
        return float(sdl2.SDL_GameControllerGetSensorDataRate(handle, _SENSOR_ACCEL))

    @property
    def gyro_enabled(self) -> bool:
        self._require_handle()
        return self._gyro_enabled

    @property
    def accel_enabled(self) -> bool:
        self._require_handle()
        return self._accel_enabled

    def update(self) -> None:
        self._require_handle()
        sdl2.SDL_GameControllerUpdate()

    def get_button(self, button: Button) -> bool:
        handle = self._require_handle()
        return bool(sdl2.SDL_GameControllerGetButton(handle, int(button)))

    def get_buttons(self) -> dict[Button, bool]:
        handle = self._require_handle()
        get_btn = sdl2.SDL_GameControllerGetButton
        return {btn: bool(get_btn(handle, code)) for btn, code, _ in _BUTTON_ITEMS}

    def get_axis(self, axis: Axis, *, apply_deadzone: bool = True) -> float:
        handle = self._require_handle()
        raw = int(sdl2.SDL_GameControllerGetAxis(handle, int(axis)))
        dz = self._deadzone if apply_deadzone else 0.0
        if axis in _TRIGGER_AXES:
            return _norm_trigger(raw, dz)
        return _norm_stick(raw, dz)

    @property
    def left_stick(self) -> tuple[float, float]:
        handle = self._require_handle()
        get_ax = sdl2.SDL_GameControllerGetAxis
        dz = self._deadzone
        return (
            _norm_stick(get_ax(handle, _AXIS_LEFT_X), dz),
            _norm_stick(get_ax(handle, _AXIS_LEFT_Y), dz),
        )

    @property
    def right_stick(self) -> tuple[float, float]:
        handle = self._require_handle()
        get_ax = sdl2.SDL_GameControllerGetAxis
        dz = self._deadzone
        return (
            _norm_stick(get_ax(handle, _AXIS_RIGHT_X), dz),
            _norm_stick(get_ax(handle, _AXIS_RIGHT_Y), dz),
        )

    @property
    def l2(self) -> float:
        return self.get_axis(Axis.L2)

    @property
    def r2(self) -> float:
        return self.get_axis(Axis.R2)

    def get_touchpad_fingers(self, touchpad: int = 0) -> tuple[TouchpadFinger, ...]:
        handle = self._require_handle()
        if touchpad < 0 or touchpad >= self._num_touchpads:
            return ()

        num_fingers = self._touchpad_finger_counts[touchpad]
        get_finger = sdl2.SDL_GameControllerGetTouchpadFinger
        state = self._tp_state
        x = self._tp_x
        y = self._tp_y
        p = self._tp_p
        state_ref = self._tp_state_ref
        x_ref = self._tp_x_ref
        y_ref = self._tp_y_ref
        p_ref = self._tp_p_ref

        fingers: list[TouchpadFinger] = []
        for finger_idx in range(num_fingers):
            if (
                get_finger(handle, touchpad, finger_idx, state_ref, x_ref, y_ref, p_ref)
                == 0
            ):
                fingers.append(
                    TouchpadFinger(
                        active=bool(state.value),
                        x=x.value,
                        y=y.value,
                        pressure=p.value,
                    )
                )

        return tuple(fingers)

    def set_gyro_enabled(self, enabled: bool) -> bool:
        handle = self._require_handle()
        if not sdl2.SDL_GameControllerHasSensor(handle, _SENSOR_GYRO):
            return False
        ok = (
            sdl2.SDL_GameControllerSetSensorEnabled(
                handle,
                _SENSOR_GYRO,
                sdl2.SDL_TRUE if enabled else sdl2.SDL_FALSE,
            )
            == 0
        )
        if ok:
            self._gyro_enabled = enabled
        return ok

    def set_accel_enabled(self, enabled: bool) -> bool:
        handle = self._require_handle()
        if not sdl2.SDL_GameControllerHasSensor(handle, _SENSOR_ACCEL):
            return False
        ok = (
            sdl2.SDL_GameControllerSetSensorEnabled(
                handle,
                _SENSOR_ACCEL,
                sdl2.SDL_TRUE if enabled else sdl2.SDL_FALSE,
            )
            == 0
        )
        if ok:
            self._accel_enabled = enabled
        return ok

    def _read_sensor(self, sensor_type: int, enabled: bool) -> Vector3 | None:
        handle = self._require_handle()
        if not enabled:
            return None
        buf = self._sensor_buf
        if sdl2.SDL_GameControllerGetSensorData(handle, sensor_type, buf, 3) != 0:
            return None
        return Vector3(buf[0], buf[1], buf[2])

    def get_gyro(self) -> Vector3 | None:
        return self._read_sensor(_SENSOR_GYRO, self._gyro_enabled)

    def get_accel(self) -> Vector3 | None:
        return self._read_sensor(_SENSOR_ACCEL, self._accel_enabled)

    def get_orientation(self) -> Orientation | None:
        handle = self._require_handle()
        if not (self._gyro_enabled and self._accel_enabled):
            return None
        get_sensor = sdl2.SDL_GameControllerGetSensorData
        buf = self._sensor_buf
        if get_sensor(handle, _SENSOR_GYRO, buf, 3) != 0:
            return None
        gx, gy, gz = buf[0], buf[1], buf[2]
        if get_sensor(handle, _SENSOR_ACCEL, buf, 3) != 0:
            return None
        ax, ay, az = buf[0], buf[1], buf[2]
        return self._imu.update(gx, gy, gz, ax, ay, az)

    def reset_orientation(self) -> None:
        self._require_handle()
        self._imu.reset()

    def set_led(self, r: int, g: int, b: int) -> bool:
        handle = self._require_handle()
        r = max(0, min(255, int(r)))
        g = max(0, min(255, int(g)))
        b = max(0, min(255, int(b)))
        return sdl2.SDL_GameControllerSetLED(handle, r, g, b) == 0

    def rumble(
        self,
        low_frequency: float,
        high_frequency: float,
        duration_ms: int = 500,
    ) -> bool:
        if not math.isfinite(low_frequency) or not math.isfinite(high_frequency):
            raise ValueError("rumble frequencies must be finite numbers")
        if isinstance(duration_ms, bool) or not isinstance(duration_ms, int):
            raise TypeError("duration_ms must be an integer")
        handle = self._require_handle()
        low = round(max(0.0, min(1.0, low_frequency)) * 0xFFFF)
        high = round(max(0.0, min(1.0, high_frequency)) * 0xFFFF)
        duration = max(0, min(60_000, duration_ms))
        return sdl2.SDL_GameControllerRumble(handle, low, high, duration) == 0

    def stop_rumble(self) -> bool:
        return self.rumble(0.0, 0.0, 0)

    def read_state(self) -> ControllerState:
        handle = self._require_handle()
        sdl2.SDL_GameControllerUpdate()

        get_btn = sdl2.SDL_GameControllerGetButton
        get_ax = sdl2.SDL_GameControllerGetAxis
        dz = self._deadzone

        buttons = {btn: bool(get_btn(handle, code)) for btn, code, _ in _BUTTON_ITEMS}
        left_stick = (
            _norm_stick(get_ax(handle, _AXIS_LEFT_X), dz),
            _norm_stick(get_ax(handle, _AXIS_LEFT_Y), dz),
        )
        right_stick = (
            _norm_stick(get_ax(handle, _AXIS_RIGHT_X), dz),
            _norm_stick(get_ax(handle, _AXIS_RIGHT_Y), dz),
        )
        l2 = _norm_trigger(get_ax(handle, _AXIS_L2), dz)
        r2 = _norm_trigger(get_ax(handle, _AXIS_R2), dz)

        fingers: list[TouchpadFinger] = []
        if self._num_touchpads > 0:
            get_finger = sdl2.SDL_GameControllerGetTouchpadFinger
            state = self._tp_state
            x = self._tp_x
            y = self._tp_y
            p = self._tp_p
            state_ref = self._tp_state_ref
            x_ref = self._tp_x_ref
            y_ref = self._tp_y_ref
            p_ref = self._tp_p_ref
            for finger_idx in range(self._touchpad_finger_counts[0]):
                if (
                    get_finger(handle, 0, finger_idx, state_ref, x_ref, y_ref, p_ref)
                    == 0
                ):
                    fingers.append(
                        TouchpadFinger(
                            active=bool(state.value),
                            x=x.value,
                            y=y.value,
                            pressure=p.value,
                        )
                    )

        gyro: Vector3 | None = None
        accel: Vector3 | None = None
        orientation: Orientation | None = None
        if self._gyro_enabled or self._accel_enabled:
            get_sensor = sdl2.SDL_GameControllerGetSensorData
            buf = self._sensor_buf
            if self._gyro_enabled and get_sensor(handle, _SENSOR_GYRO, buf, 3) == 0:
                gyro = Vector3(buf[0], buf[1], buf[2])
            if self._accel_enabled and get_sensor(handle, _SENSOR_ACCEL, buf, 3) == 0:
                accel = Vector3(buf[0], buf[1], buf[2])
            if gyro is not None and accel is not None:
                orientation = self._imu.update(
                    gyro.x,
                    gyro.y,
                    gyro.z,
                    accel.x,
                    accel.y,
                    accel.z,
                )

        return ControllerState(
            buttons=buttons,
            left_stick=left_stick,
            right_stick=right_stick,
            l2=l2,
            r2=r2,
            touchpad=tuple(fingers),
            gyro=gyro,
            accel=accel,
            orientation=orientation,
        )

    def read_state_dict(self) -> dict[str, Any]:
        handle = self._require_handle()
        sdl2.SDL_GameControllerUpdate()

        get_btn = sdl2.SDL_GameControllerGetButton
        get_ax = sdl2.SDL_GameControllerGetAxis
        dz = self._deadzone

        buttons = {name: bool(get_btn(handle, code)) for _, code, name in _BUTTON_ITEMS}
        left_stick = {
            "x": _norm_stick(get_ax(handle, _AXIS_LEFT_X), dz),
            "y": _norm_stick(get_ax(handle, _AXIS_LEFT_Y), dz),
        }
        right_stick = {
            "x": _norm_stick(get_ax(handle, _AXIS_RIGHT_X), dz),
            "y": _norm_stick(get_ax(handle, _AXIS_RIGHT_Y), dz),
        }
        l2 = _norm_trigger(get_ax(handle, _AXIS_L2), dz)
        r2 = _norm_trigger(get_ax(handle, _AXIS_R2), dz)

        touchpad: list[dict[str, Any]] = []
        if self._num_touchpads > 0:
            get_finger = sdl2.SDL_GameControllerGetTouchpadFinger
            state = self._tp_state
            x = self._tp_x
            y = self._tp_y
            p = self._tp_p
            state_ref = self._tp_state_ref
            x_ref = self._tp_x_ref
            y_ref = self._tp_y_ref
            p_ref = self._tp_p_ref
            for finger_idx in range(self._touchpad_finger_counts[0]):
                if (
                    get_finger(handle, 0, finger_idx, state_ref, x_ref, y_ref, p_ref)
                    == 0
                ):
                    touchpad.append(
                        {
                            "active": bool(state.value),
                            "x": x.value,
                            "y": y.value,
                            "pressure": p.value,
                        }
                    )

        gyro: dict[str, float] | None = None
        accel: dict[str, float] | None = None
        orientation: dict[str, float] | None = None
        if self._gyro_enabled or self._accel_enabled:
            get_sensor = sdl2.SDL_GameControllerGetSensorData
            buf = self._sensor_buf
            gx = gy = gz = 0.0
            ax = ay = az = 0.0
            has_g = False
            has_a = False
            if self._gyro_enabled and get_sensor(handle, _SENSOR_GYRO, buf, 3) == 0:
                gx, gy, gz = buf[0], buf[1], buf[2]
                gyro = {"x": gx, "y": gy, "z": gz}
                has_g = True
            if self._accel_enabled and get_sensor(handle, _SENSOR_ACCEL, buf, 3) == 0:
                ax, ay, az = buf[0], buf[1], buf[2]
                accel = {"x": ax, "y": ay, "z": az}
                has_a = True
            if has_g and has_a:
                orientation = self._imu.update_dict(gx, gy, gz, ax, ay, az)

        return {
            "buttons": buttons,
            "left_stick": left_stick,
            "right_stick": right_stick,
            "l2": l2,
            "r2": r2,
            "touchpad": touchpad,
            "gyro": gyro,
            "accel": accel,
            "orientation": orientation,
        }
