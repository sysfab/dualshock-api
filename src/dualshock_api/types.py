from dataclasses import dataclass
from enum import IntEnum, StrEnum

from ._sdl_loader import configure_sdl_dll_path

configure_sdl_dll_path()

import sdl2


class DualShockError(Exception):
    pass


class DualShockNotFoundError(DualShockError):
    pass


class DualShockConnectionError(DualShockError):
    pass


class ControllerType(StrEnum):
    PS3 = "ps3"
    PS4 = "ps4"
    PS5 = "ps5"
    UNKNOWN = "unknown"


class PowerLevel(StrEnum):
    UNKNOWN = "unknown"
    EMPTY = "empty"
    LOW = "low"
    MEDIUM = "medium"
    FULL = "full"
    WIRED = "wired"
    MAX = "max"


class ConnectionType(StrEnum):
    USB = "usb"
    BLUETOOTH = "bluetooth"
    UNKNOWN = "unknown"


class Button(IntEnum):
    CROSS = sdl2.SDL_CONTROLLER_BUTTON_A
    CIRCLE = sdl2.SDL_CONTROLLER_BUTTON_B
    SQUARE = sdl2.SDL_CONTROLLER_BUTTON_X
    TRIANGLE = sdl2.SDL_CONTROLLER_BUTTON_Y
    SHARE = sdl2.SDL_CONTROLLER_BUTTON_BACK
    PS = sdl2.SDL_CONTROLLER_BUTTON_GUIDE
    OPTIONS = sdl2.SDL_CONTROLLER_BUTTON_START
    L3 = sdl2.SDL_CONTROLLER_BUTTON_LEFTSTICK
    R3 = sdl2.SDL_CONTROLLER_BUTTON_RIGHTSTICK
    L1 = sdl2.SDL_CONTROLLER_BUTTON_LEFTSHOULDER
    R1 = sdl2.SDL_CONTROLLER_BUTTON_RIGHTSHOULDER
    DPAD_UP = sdl2.SDL_CONTROLLER_BUTTON_DPAD_UP
    DPAD_DOWN = sdl2.SDL_CONTROLLER_BUTTON_DPAD_DOWN
    DPAD_LEFT = sdl2.SDL_CONTROLLER_BUTTON_DPAD_LEFT
    DPAD_RIGHT = sdl2.SDL_CONTROLLER_BUTTON_DPAD_RIGHT
    TOUCHPAD = sdl2.SDL_CONTROLLER_BUTTON_TOUCHPAD


class Axis(IntEnum):
    LEFT_X = sdl2.SDL_CONTROLLER_AXIS_LEFTX
    LEFT_Y = sdl2.SDL_CONTROLLER_AXIS_LEFTY
    RIGHT_X = sdl2.SDL_CONTROLLER_AXIS_RIGHTX
    RIGHT_Y = sdl2.SDL_CONTROLLER_AXIS_RIGHTY
    L2 = sdl2.SDL_CONTROLLER_AXIS_TRIGGERLEFT
    R2 = sdl2.SDL_CONTROLLER_AXIS_TRIGGERRIGHT


@dataclass(frozen=True, slots=True)
class ControllerInfo:
    device_index: int
    name: str
    controller_type: ControllerType
    vendor_id: int
    product_id: int
    path: str | None = None


@dataclass(frozen=True, slots=True)
class TouchpadFinger:
    active: bool
    x: float
    y: float
    pressure: float


@dataclass(frozen=True, slots=True)
class Vector3:
    x: float
    y: float
    z: float


@dataclass(frozen=True, slots=True)
class Orientation:
    pitch: float
    roll: float
    yaw: float
    qw: float
    qx: float
    qy: float
    qz: float


@dataclass(frozen=True, slots=True)
class ControllerState:
    buttons: dict[Button, bool]
    left_stick: tuple[float, float]
    right_stick: tuple[float, float]
    l2: float
    r2: float
    touchpad: tuple[TouchpadFinger, ...]
    gyro: Vector3 | None
    accel: Vector3 | None
    orientation: Orientation | None = None
