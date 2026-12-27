from importlib.metadata import PackageNotFoundError, version

from ._sdl_loader import configure_sdl_dll_path

configure_sdl_dll_path()

try:
    __version__ = version("dualshock-api")
except PackageNotFoundError:
    __version__ = "1.0.0"

from .cli import create_app, main, run_server
from .dualshock import DualShock
from .http_api import create_http_app, create_http_router
from .imu import OrientationFilter
from .service import DualShockService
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
from .web_ui_server import create_web_ui_app
from .ws_api import SUPPORTED_ACTIONS, create_ws_app, create_ws_router

__all__ = [
    "SUPPORTED_ACTIONS",
    "__version__",
    "Axis",
    "Button",
    "ConnectionType",
    "ControllerInfo",
    "ControllerState",
    "ControllerType",
    "DualShock",
    "DualShockConnectionError",
    "DualShockError",
    "DualShockNotFoundError",
    "DualShockService",
    "Orientation",
    "OrientationFilter",
    "PowerLevel",
    "TouchpadFinger",
    "Vector3",
    "create_app",
    "create_http_app",
    "create_http_router",
    "create_web_ui_app",
    "create_ws_app",
    "create_ws_router",
    "main",
    "run_server",
]
