import math
import threading
import time
from typing import Any

import orjson

from .dualshock import DualShock
from .types import (
    Axis,
    Button,
    ControllerInfo,
    DualShockNotFoundError,
    Orientation,
    TouchpadFinger,
    Vector3,
)


def serialize_info(info: ControllerInfo | None) -> dict[str, Any] | None:
    if info is None:
        return None
    return {
        "device_index": info.device_index,
        "name": info.name,
        "controller_type": info.controller_type.value,
        "vendor_id": info.vendor_id,
        "product_id": info.product_id,
        "path": info.path,
    }


def serialize_touchpad_finger(finger: TouchpadFinger) -> dict[str, Any]:
    return {
        "active": finger.active,
        "x": finger.x,
        "y": finger.y,
        "pressure": finger.pressure,
    }


def serialize_vector3(vec: Vector3 | None) -> dict[str, float] | None:
    if vec is None:
        return None
    return {"x": vec.x, "y": vec.y, "z": vec.z}


def serialize_orientation(ori: Orientation | None) -> dict[str, float] | None:
    if ori is None:
        return None
    return {
        "pitch": ori.pitch,
        "roll": ori.roll,
        "yaw": ori.yaw,
        "qw": ori.qw,
        "qx": ori.qx,
        "qy": ori.qy,
        "qz": ori.qz,
    }


def parse_button(name: str) -> Button:
    key = name.strip().upper()
    try:
        return Button[key]
    except KeyError as exc:
        valid = ", ".join(b.name.lower() for b in Button)
        raise ValueError(f"Unknown button '{name}'. Valid buttons: {valid}") from exc


def parse_axis(name: str) -> Axis:
    key = name.strip().upper()
    try:
        return Axis[key]
    except KeyError as exc:
        valid = ", ".join(a.name.lower() for a in Axis)
        raise ValueError(f"Unknown axis '{name}'. Valid axes: {valid}") from exc


class DualShockService:
    def __init__(
        self,
        controller: DualShock | None = None,
        *,
        deadzone: float = 0.05,
        include_dualsense: bool = False,
        max_waiters: int = 4,
    ) -> None:
        self._lock = threading.RLock()
        self._wait_semaphore = threading.BoundedSemaphore(max(1, max_waiters))
        self._controller = (
            controller
            if controller is not None
            else DualShock(
                deadzone=deadzone,
                include_dualsense=include_dualsense,
                auto_connect=False,
            )
        )

    @property
    def controller(self) -> DualShock:
        return self._controller

    def detect(self, *, include_dualsense: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            return [
                serialize_info(info)
                for info in DualShock.detect(include_dualsense=include_dualsense)
                if info is not None
            ]

    def is_available(self, *, include_dualsense: bool = False) -> bool:
        with self._lock:
            return DualShock.is_available(include_dualsense=include_dualsense)

    def wait_for_controller(
        self,
        *,
        timeout: float | None = None,
        poll_interval: float = 0.1,
        include_dualsense: bool = False,
    ) -> dict[str, Any]:
        if not math.isfinite(poll_interval) or poll_interval < 0.001:
            raise ValueError("poll_interval must be a finite number >= 0.001")
        if timeout is not None and (not math.isfinite(timeout) or timeout < 0.0):
            raise ValueError("timeout must be a finite number >= 0")

        if not self._wait_semaphore.acquire(blocking=False):
            raise ValueError("Too many concurrent wait_for_controller requests")

        try:
            deadline = None if timeout is None else time.monotonic() + timeout
            while True:
                with self._lock:
                    controllers = DualShock.detect(include_dualsense=include_dualsense)
                if controllers:
                    return serialize_info(controllers[0]) or {}
                if deadline is not None and time.monotonic() >= deadline:
                    raise DualShockNotFoundError(
                        "Timed out waiting for a DualShock controller"
                    )
                time.sleep(poll_interval)
        finally:
            self._wait_semaphore.release()

    def connect(
        self,
        *,
        device_index: int | None = None,
        deadzone: float | None = None,
        include_dualsense: bool | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            if deadzone is not None:
                self._controller.deadzone = deadzone
            if include_dualsense is not None:
                self._controller._include_dualsense = include_dualsense
            self._controller.connect(device_index)
            return self.get_status()

    def close(self) -> dict[str, Any]:
        with self._lock:
            self._controller.close()
            return self.get_status()

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            connected = self._controller.is_connected
            return {
                "connected": connected,
                "deadzone": self._controller.deadzone,
                "info": serialize_info(self._controller.info),
            }

    def get_deadzone(self) -> float:
        with self._lock:
            return self._controller.deadzone

    def set_deadzone(self, value: float) -> float:
        with self._lock:
            self._controller.deadzone = value
            return self._controller.deadzone

    def get_metadata(self) -> dict[str, Any]:
        with self._lock:
            c = self._controller
            return {
                "connected": c.is_connected,
                "info": serialize_info(c.info),
                "name": c.name,
                "serial": c.serial,
                "controller_type": c.controller_type.value,
                "battery_level": c.battery_level.value,
                "player_index": c.player_index,
                "deadzone": c.deadzone,
                "capabilities": {
                    "led": c.has_led,
                    "rumble": c.has_rumble,
                    "gyro": c.has_gyro,
                    "accel": c.has_accel,
                },
                "sensor_rates_hz": {
                    "gyro": c.gyro_rate_hz,
                    "accel": c.accel_rate_hz,
                },
                "sensors_enabled": {
                    "gyro": c.gyro_enabled,
                    "accel": c.accel_enabled,
                },
                "hardware": {
                    "vendor_id": c.vendor_id,
                    "product_id": c.product_id,
                    "firmware_version": c.firmware_version,
                    "product_version": c.product_version,
                    "connection_type": c.connection_type.value,
                },
            }

    def get_hardware_metadata(self) -> dict[str, Any]:
        with self._lock:
            c = self._controller
            return {
                "vendor_id": c.vendor_id,
                "product_id": c.product_id,
                "firmware_version": c.firmware_version,
                "product_version": c.product_version,
                "connection_type": c.connection_type.value,
            }

    def get_name(self) -> str:
        with self._lock:
            return self._controller.name

    def get_serial(self) -> str | None:
        with self._lock:
            return self._controller.serial

    def get_controller_type(self) -> str:
        with self._lock:
            return self._controller.controller_type.value

    def get_battery_level(self) -> str:
        with self._lock:
            return self._controller.battery_level.value

    def get_player_index(self) -> int:
        with self._lock:
            return self._controller.player_index

    def set_player_index(self, index: int) -> int:
        with self._lock:
            self._controller.player_index = index
            return self._controller.player_index

    def get_capabilities(self) -> dict[str, bool]:
        with self._lock:
            c = self._controller
            return {
                "led": c.has_led,
                "rumble": c.has_rumble,
                "gyro": c.has_gyro,
                "accel": c.has_accel,
            }

    def update(self) -> None:
        with self._lock:
            self._controller.update()

    def read_state(self) -> dict[str, Any]:
        with self._lock:
            return self._controller.read_state_dict()

    def read_state_json(self) -> bytes:
        with self._lock:
            return orjson.dumps(self._controller.read_state_dict())

    def get_buttons(self, *, refresh: bool = True) -> dict[str, bool]:
        with self._lock:
            if refresh:
                self._controller.update()
            return {
                button.name.lower(): pressed
                for button, pressed in self._controller.get_buttons().items()
            }

    def get_button(self, name: str, *, refresh: bool = True) -> dict[str, Any]:
        button = parse_button(name)
        with self._lock:
            if refresh:
                self._controller.update()
            return {
                "button": button.name.lower(),
                "pressed": self._controller.get_button(button),
            }

    def get_axes(
        self, *, apply_deadzone: bool = True, refresh: bool = True
    ) -> dict[str, float]:
        with self._lock:
            if refresh:
                self._controller.update()
            return {
                axis.name.lower(): self._controller.get_axis(
                    axis,
                    apply_deadzone=apply_deadzone,
                )
                for axis in Axis
            }

    def get_axis(
        self,
        name: str,
        *,
        apply_deadzone: bool = True,
        refresh: bool = True,
    ) -> dict[str, Any]:
        axis = parse_axis(name)
        with self._lock:
            if refresh:
                self._controller.update()
            return {
                "axis": axis.name.lower(),
                "value": self._controller.get_axis(axis, apply_deadzone=apply_deadzone),
            }

    def get_sticks(self, *, refresh: bool = True) -> dict[str, dict[str, float]]:
        with self._lock:
            if refresh:
                self._controller.update()
            lx, ly = self._controller.left_stick
            rx, ry = self._controller.right_stick
            return {
                "left": {"x": lx, "y": ly},
                "right": {"x": rx, "y": ry},
            }

    def get_triggers(self, *, refresh: bool = True) -> dict[str, float]:
        with self._lock:
            if refresh:
                self._controller.update()
            return {
                "l2": self._controller.l2,
                "r2": self._controller.r2,
            }

    def get_touchpad(
        self, *, touchpad: int = 0, refresh: bool = True
    ) -> dict[str, Any]:
        with self._lock:
            if refresh:
                self._controller.update()
            fingers = self._controller.get_touchpad_fingers(touchpad)
            return {
                "touchpad": touchpad,
                "fingers": [serialize_touchpad_finger(f) for f in fingers],
            }

    def set_gyro_enabled(self, enabled: bool) -> dict[str, bool]:
        with self._lock:
            ok = self._controller.set_gyro_enabled(enabled)
            return {"sensor": "gyro", "enabled": enabled, "ok": ok}

    def set_accel_enabled(self, enabled: bool) -> dict[str, bool]:
        with self._lock:
            ok = self._controller.set_accel_enabled(enabled)
            return {"sensor": "accel", "enabled": enabled, "ok": ok}

    def get_gyro(self, *, refresh: bool = True) -> dict[str, float] | None:
        with self._lock:
            if refresh:
                self._controller.update()
            return serialize_vector3(self._controller.get_gyro())

    def get_accel(self, *, refresh: bool = True) -> dict[str, float] | None:
        with self._lock:
            if refresh:
                self._controller.update()
            return serialize_vector3(self._controller.get_accel())

    def get_orientation(self, *, refresh: bool = True) -> dict[str, float] | None:
        with self._lock:
            if refresh:
                self._controller.update()
            return serialize_orientation(self._controller.get_orientation())

    def reset_orientation(self) -> dict[str, bool]:
        with self._lock:
            self._controller.reset_orientation()
            return {"ok": True}

    def set_led(self, r: int, g: int, b: int) -> dict[str, Any]:
        with self._lock:
            ok = self._controller.set_led(r, g, b)
            return {
                "r": max(0, min(255, int(r))),
                "g": max(0, min(255, int(g))),
                "b": max(0, min(255, int(b))),
                "ok": ok,
            }

    def rumble(
        self,
        low_frequency: float,
        high_frequency: float,
        duration_ms: int = 500,
    ) -> dict[str, Any]:
        with self._lock:
            ok = self._controller.rumble(low_frequency, high_frequency, duration_ms)
            return {
                "low_frequency": low_frequency,
                "high_frequency": high_frequency,
                "duration_ms": duration_ms,
                "ok": ok,
            }

    def stop_rumble(self) -> dict[str, bool]:
        with self._lock:
            ok = self._controller.stop_rumble()
            return {"ok": ok}
