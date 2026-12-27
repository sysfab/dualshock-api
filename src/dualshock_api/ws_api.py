import asyncio
import math
import time
from typing import Any

import orjson
from fastapi import APIRouter, FastAPI, WebSocket, WebSocketDisconnect

from .service import DualShockService
from .types import (
    DualShockConnectionError,
    DualShockError,
    DualShockNotFoundError,
)

MAX_WS_MESSAGE_BYTES = 16_384
DEFAULT_MAX_WS_CONNECTIONS = 32
DEFAULT_WS_SEND_TIMEOUT = 2.0
_MISSING = object()

SUPPORTED_ACTIONS: tuple[str, ...] = tuple(
    sorted(
        {
            "detect",
            "is_available",
            "wait_for_controller",
            "connect",
            "disconnect",
            "get_status",
            "get_deadzone",
            "set_deadzone",
            "get_metadata",
            "get_hardware",
            "get_name",
            "get_serial",
            "get_controller_type",
            "get_battery_level",
            "get_player_index",
            "set_player_index",
            "get_capabilities",
            "update",
            "read_state",
            "get_buttons",
            "get_button",
            "get_axes",
            "get_axis",
            "get_sticks",
            "get_triggers",
            "get_touchpad",
            "set_gyro_enabled",
            "set_accel_enabled",
            "get_gyro",
            "get_accel",
            "get_orientation",
            "reset_orientation",
            "set_led",
            "rumble",
            "stop_rumble",
            "subscribe",
            "unsubscribe",
            "subscribe_events",
            "unsubscribe_events",
            "list_actions",
        }
    )
)


def _require_bool(
    params: dict[str, Any], key: str, default: bool | object = _MISSING
) -> bool:
    if key not in params:
        if default is _MISSING:
            raise ValueError(f"Missing required parameter '{key}'")
        return bool(default)
    value = params[key]
    if not isinstance(value, bool):
        raise TypeError(f"Parameter '{key}' must be a boolean")
    return value


def _optional_bool(params: dict[str, Any], key: str) -> bool | None:
    if key not in params or params[key] is None:
        return None
    value = params[key]
    if not isinstance(value, bool):
        raise TypeError(f"Parameter '{key}' must be a boolean or null")
    return value


def _require_int(
    params: dict[str, Any], key: str, default: int | object = _MISSING
) -> int:
    if key not in params:
        if default is _MISSING:
            raise ValueError(f"Missing required parameter '{key}'")
        return int(default)
    value = params[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"Parameter '{key}' must be an integer")
    return value


def _optional_int(params: dict[str, Any], key: str) -> int | None:
    if key not in params or params[key] is None:
        return None
    value = params[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"Parameter '{key}' must be an integer or null")
    return value


def _require_float(
    params: dict[str, Any], key: str, default: float | object = _MISSING
) -> float:
    if key not in params:
        if default is _MISSING:
            raise ValueError(f"Missing required parameter '{key}'")
        return float(default)
    value = params[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"Parameter '{key}' must be a number")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"Parameter '{key}' must be finite")
    return result


def _optional_float(params: dict[str, Any], key: str) -> float | None:
    if key not in params or params[key] is None:
        return None
    value = params[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"Parameter '{key}' must be a number or null")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"Parameter '{key}' must be finite")
    return result


def _require_str(params: dict[str, Any], key: str) -> str:
    if key not in params:
        raise ValueError(f"Missing required parameter '{key}'")
    value = params[key]
    if not isinstance(value, str):
        raise TypeError(f"Parameter '{key}' must be a string")
    return value


def _success_frame(action: str, data: Any, req_id: Any = _MISSING) -> dict[str, Any]:
    frame: dict[str, Any] = {"action": action, "ok": True, "data": data}
    if req_id is not _MISSING:
        frame["id"] = req_id
    return frame


def _error_frame(
    code: str,
    message: str,
    action: str | None = None,
    req_id: Any = _MISSING,
) -> dict[str, Any]:
    frame: dict[str, Any] = {
        "ok": False,
        "error": {"code": code, "message": message},
    }
    if req_id is not _MISSING:
        frame["id"] = req_id
    if action is not None:
        frame["action"] = action
    return frame


async def _dispatch_service_action(
    service: DualShockService,
    action: str,
    params: dict[str, Any],
) -> Any:
    match action:
        case "detect":
            return service.detect(
                include_dualsense=_require_bool(params, "include_dualsense", False),
            )
        case "is_available":
            return service.is_available(
                include_dualsense=_require_bool(params, "include_dualsense", False),
            )
        case "wait_for_controller":
            timeout = _optional_float(params, "timeout")
            poll_interval = _require_float(params, "poll_interval", 0.1)
            include_dualsense = _require_bool(params, "include_dualsense", False)
            if poll_interval <= 0:
                raise ValueError("Parameter 'poll_interval' must be > 0")
            if timeout is not None and timeout < 0:
                raise ValueError("Parameter 'timeout' must be >= 0")
            return await asyncio.to_thread(
                service.wait_for_controller,
                timeout=timeout,
                poll_interval=poll_interval,
                include_dualsense=include_dualsense,
            )
        case "connect":
            return service.connect(
                device_index=_optional_int(params, "device_index"),
                deadzone=_optional_float(params, "deadzone"),
                include_dualsense=_optional_bool(params, "include_dualsense"),
            )
        case "disconnect":
            return service.close()
        case "get_status":
            return service.get_status()
        case "get_deadzone":
            return service.get_deadzone()
        case "set_deadzone":
            return service.set_deadzone(_require_float(params, "deadzone"))
        case "get_metadata":
            return service.get_metadata()
        case "get_hardware":
            return service.get_hardware_metadata()
        case "get_name":
            return service.get_name()
        case "get_serial":
            return service.get_serial()
        case "get_controller_type":
            return service.get_controller_type()
        case "get_battery_level":
            return service.get_battery_level()
        case "get_player_index":
            return service.get_player_index()
        case "set_player_index":
            return service.set_player_index(_require_int(params, "player_index"))
        case "get_capabilities":
            return service.get_capabilities()
        case "update":
            return service.update()
        case "read_state":
            return service.read_state()
        case "get_buttons":
            return service.get_buttons(
                refresh=_require_bool(params, "refresh", True),
            )
        case "get_button":
            return service.get_button(
                _require_str(params, "button"),
                refresh=_require_bool(params, "refresh", True),
            )
        case "get_axes":
            return service.get_axes(
                apply_deadzone=_require_bool(params, "apply_deadzone", True),
                refresh=_require_bool(params, "refresh", True),
            )
        case "get_axis":
            return service.get_axis(
                _require_str(params, "axis"),
                apply_deadzone=_require_bool(params, "apply_deadzone", True),
                refresh=_require_bool(params, "refresh", True),
            )
        case "get_sticks":
            return service.get_sticks(
                refresh=_require_bool(params, "refresh", True),
            )
        case "get_triggers":
            return service.get_triggers(
                refresh=_require_bool(params, "refresh", True),
            )
        case "get_touchpad":
            touchpad = _require_int(params, "touchpad", 0)
            if touchpad < 0:
                raise ValueError("Parameter 'touchpad' must be >= 0")
            return service.get_touchpad(
                touchpad=touchpad,
                refresh=_require_bool(params, "refresh", True),
            )
        case "set_gyro_enabled":
            return service.set_gyro_enabled(_require_bool(params, "enabled"))
        case "set_accel_enabled":
            return service.set_accel_enabled(_require_bool(params, "enabled"))
        case "get_gyro":
            return service.get_gyro(
                refresh=_require_bool(params, "refresh", True),
            )
        case "get_accel":
            return service.get_accel(
                refresh=_require_bool(params, "refresh", True),
            )
        case "get_orientation":
            return service.get_orientation(
                refresh=_require_bool(params, "refresh", True),
            )
        case "reset_orientation":
            return service.reset_orientation()
        case "set_led":
            return service.set_led(
                _require_int(params, "r"),
                _require_int(params, "g"),
                _require_int(params, "b"),
            )
        case "rumble":
            return service.rumble(
                _require_float(params, "low_frequency"),
                _require_float(params, "high_frequency"),
                _require_int(params, "duration_ms", 500),
            )
        case "stop_rumble":
            return service.stop_rumble()
        case "list_actions":
            return list(SUPPORTED_ACTIONS)
        case _:
            raise ValueError(f"Unknown action '{action}'")


def create_ws_router(
    service: DualShockService,
    *,
    max_connections: int = DEFAULT_MAX_WS_CONNECTIONS,
    max_message_bytes: int = MAX_WS_MESSAGE_BYTES,
    send_timeout: float = DEFAULT_WS_SEND_TIMEOUT,
) -> APIRouter:
    if max_connections < 1:
        raise ValueError("max_connections must be >= 1")
    if max_message_bytes < 64:
        raise ValueError("max_message_bytes must be >= 64")

    router = APIRouter()
    active_connections = 0

    @router.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket) -> None:
        nonlocal active_connections

        if active_connections >= max_connections:
            await websocket.close(code=1013, reason="Too many connections")
            return

        await websocket.accept()
        active_connections += 1
        send_lock = asyncio.Lock()
        stream_task: asyncio.Task[None] | None = None
        event_task: asyncio.Task[None] | None = None

        async def send_frame(frame: dict[str, Any]) -> None:
            text = orjson.dumps(frame).decode("utf-8")
            async with send_lock:
                async with asyncio.timeout(send_timeout):
                    await websocket.send_text(text)

        async def send_raw_text(text: str) -> None:
            async with send_lock:
                async with asyncio.timeout(send_timeout):
                    await websocket.send_text(text)

        async def stop_stream() -> None:
            nonlocal stream_task
            if stream_task is not None:
                task = stream_task
                stream_task = None
                if not task.done():
                    task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

        async def stop_events() -> None:
            nonlocal event_task
            if event_task is not None:
                task = event_task
                event_task = None
                if not task.done():
                    task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

        async def event_loop(
            hz: float, axis_threshold: float, include_axes: bool
        ) -> None:
            interval = 1.0 / hz
            next_tick = time.perf_counter()
            was_connected = False
            prev_buttons: dict[str, bool] | None = None
            prev_touch: list[tuple[bool, float, float]] | None = None
            prev_axes: dict[str, float] | None = None

            try:
                while True:
                    try:
                        state = service.read_state()
                    except DualShockConnectionError as exc:
                        if was_connected:
                            was_connected = False
                            prev_buttons = None
                            prev_touch = None
                            prev_axes = None
                            await send_frame(
                                {
                                    "event": "disconnected",
                                    "data": {"message": str(exc)},
                                }
                            )
                        next_tick += interval
                        now = time.perf_counter()
                        delay = next_tick - now
                        if delay > 0.0:
                            await asyncio.sleep(delay)
                        else:
                            if -delay > interval:
                                next_tick = now
                            await asyncio.sleep(0)
                        continue
                    except DualShockError as exc:
                        await send_frame(
                            {
                                "event": "error",
                                "error": {
                                    "code": "dualshock_error",
                                    "message": str(exc),
                                },
                            }
                        )
                        return

                    if not was_connected:
                        was_connected = True
                        await send_frame(
                            {"event": "connected", "data": service.get_status()}
                        )

                    buttons = state["buttons"]
                    if prev_buttons is not None:
                        for name, pressed in buttons.items():
                            if pressed != prev_buttons.get(name, False):
                                await send_frame(
                                    {
                                        "event": "button_down"
                                        if pressed
                                        else "button_up",
                                        "data": {"button": name},
                                    }
                                )
                    prev_buttons = buttons

                    fingers = state["touchpad"]
                    curr_touch = [
                        (bool(f["active"]), float(f["x"]), float(f["y"]))
                        for f in fingers
                    ]
                    if prev_touch is not None:
                        for idx, f in enumerate(fingers):
                            active = bool(f["active"])
                            prev_active = (
                                prev_touch[idx][0] if idx < len(prev_touch) else False
                            )
                            if active and not prev_active:
                                await send_frame(
                                    {
                                        "event": "touch_down",
                                        "data": {
                                            "finger": idx,
                                            "x": f["x"],
                                            "y": f["y"],
                                            "pressure": f["pressure"],
                                        },
                                    }
                                )
                            elif not active and prev_active:
                                await send_frame(
                                    {"event": "touch_up", "data": {"finger": idx}}
                                )
                            elif (
                                active
                                and prev_active
                                and idx < len(prev_touch)
                                and (
                                    abs(f["x"] - prev_touch[idx][1]) >= 0.005
                                    or abs(f["y"] - prev_touch[idx][2]) >= 0.005
                                )
                            ):
                                await send_frame(
                                    {
                                        "event": "touch_move",
                                        "data": {
                                            "finger": idx,
                                            "x": f["x"],
                                            "y": f["y"],
                                            "pressure": f["pressure"],
                                        },
                                    }
                                )
                    prev_touch = curr_touch

                    if include_axes:
                        curr_axes = {
                            "left_x": state["left_stick"]["x"],
                            "left_y": state["left_stick"]["y"],
                            "right_x": state["right_stick"]["x"],
                            "right_y": state["right_stick"]["y"],
                            "l2": state["l2"],
                            "r2": state["r2"],
                        }
                        if prev_axes is not None:
                            for axis_name, val in curr_axes.items():
                                if abs(val - prev_axes[axis_name]) >= axis_threshold:
                                    await send_frame(
                                        {
                                            "event": "axis_change",
                                            "data": {"axis": axis_name, "value": val},
                                        }
                                    )
                                    prev_axes[axis_name] = val
                        else:
                            prev_axes = curr_axes

                    next_tick += interval
                    now = time.perf_counter()
                    delay = next_tick - now
                    if delay > 0.0:
                        await asyncio.sleep(delay)
                    else:
                        if -delay > interval:
                            next_tick = now
                        await asyncio.sleep(0)
            except (
                asyncio.CancelledError,
                TimeoutError,
                WebSocketDisconnect,
                RuntimeError,
            ):
                return

        async def stream_loop(hz: float) -> None:
            interval = 1.0 / hz
            next_tick = time.perf_counter()
            try:
                while True:
                    try:
                        state_json = service.read_state_json().decode("utf-8")
                    except DualShockConnectionError as exc:
                        await send_frame(
                            {
                                "event": "error",
                                "error": {
                                    "code": "not_connected",
                                    "message": str(exc),
                                },
                            }
                        )
                        return
                    except DualShockError as exc:
                        await send_frame(
                            {
                                "event": "error",
                                "error": {
                                    "code": "dualshock_error",
                                    "message": str(exc),
                                },
                            }
                        )
                        return
                    await send_raw_text(f'{{"event":"state","data":{state_json}}}')
                    next_tick += interval
                    now = time.perf_counter()
                    delay = next_tick - now
                    if delay > 0.0:
                        await asyncio.sleep(delay)
                    else:
                        if -delay > interval:
                            next_tick = now
                        await asyncio.sleep(0)
            except (
                asyncio.CancelledError,
                TimeoutError,
                WebSocketDisconnect,
                RuntimeError,
            ):
                return

        try:
            while True:
                raw = await websocket.receive_text()
                if len(raw.encode("utf-8")) > max_message_bytes:
                    await send_frame(
                        _error_frame(
                            "invalid_request",
                            f"Message exceeds maximum size of {max_message_bytes} bytes",
                        )
                    )
                    continue
                try:
                    payload = orjson.loads(raw)
                except orjson.JSONDecodeError as exc:
                    await send_frame(
                        _error_frame("invalid_request", f"Invalid JSON: {exc}")
                    )
                    continue

                if not isinstance(payload, dict):
                    await send_frame(
                        _error_frame("invalid_request", "Request must be a JSON object")
                    )
                    continue

                req_id = payload.get("id", _MISSING)
                action = payload.get("action")
                if not isinstance(action, str) or not action:
                    await send_frame(
                        _error_frame(
                            "invalid_request",
                            "Field 'action' must be a non-empty string",
                            req_id=req_id,
                        )
                    )
                    continue

                raw_params = payload.get("params")
                if raw_params is None:
                    params: dict[str, Any] = {}
                elif isinstance(raw_params, dict):
                    params = raw_params
                else:
                    await send_frame(
                        _error_frame(
                            "invalid_request",
                            "Field 'params' must be an object",
                            action=action,
                            req_id=req_id,
                        )
                    )
                    continue

                try:
                    if action == "subscribe":
                        hz = _require_float(params, "hz", 30.0)
                        if hz <= 0 or hz > 1000:
                            raise ValueError("Parameter 'hz' must be in (0, 1000]")
                        await stop_stream()
                        await send_frame(
                            _success_frame(
                                action, {"subscribed": True, "hz": hz}, req_id=req_id
                            )
                        )
                        stream_task = asyncio.create_task(stream_loop(hz))
                        continue

                    if action == "unsubscribe":
                        await stop_stream()
                        await send_frame(
                            _success_frame(action, {"subscribed": False}, req_id=req_id)
                        )
                        continue

                    if action == "subscribe_events":
                        hz = _require_float(params, "hz", 250.0)
                        if hz <= 0 or hz > 1000:
                            raise ValueError("Parameter 'hz' must be in (0, 1000]")
                        axis_threshold = _require_float(params, "axis_threshold", 0.02)
                        if axis_threshold < 0 or axis_threshold > 1:
                            raise ValueError(
                                "Parameter 'axis_threshold' must be in [0, 1]"
                            )
                        include_axes = _require_bool(params, "include_axes", False)
                        await stop_events()
                        await send_frame(
                            _success_frame(
                                action,
                                {
                                    "subscribed_events": True,
                                    "hz": hz,
                                    "axis_threshold": axis_threshold,
                                    "include_axes": include_axes,
                                },
                                req_id=req_id,
                            )
                        )
                        event_task = asyncio.create_task(
                            event_loop(hz, axis_threshold, include_axes)
                        )
                        continue

                    if action == "unsubscribe_events":
                        await stop_events()
                        await send_frame(
                            _success_frame(
                                action, {"subscribed_events": False}, req_id=req_id
                            )
                        )
                        continue

                    result = await _dispatch_service_action(service, action, params)
                    await send_frame(_success_frame(action, result, req_id=req_id))
                except DualShockNotFoundError as exc:
                    await send_frame(
                        _error_frame(
                            "not_found", str(exc), action=action, req_id=req_id
                        )
                    )
                except DualShockConnectionError as exc:
                    await send_frame(
                        _error_frame(
                            "not_connected", str(exc), action=action, req_id=req_id
                        )
                    )
                except (ValueError, TypeError) as exc:
                    await send_frame(
                        _error_frame(
                            "invalid_request", str(exc), action=action, req_id=req_id
                        )
                    )
                except DualShockError as exc:
                    await send_frame(
                        _error_frame(
                            "dualshock_error", str(exc), action=action, req_id=req_id
                        )
                    )
        except WebSocketDisconnect, TimeoutError:
            pass
        finally:
            active_connections -= 1
            await stop_stream()
            await stop_events()

    return router


def create_ws_app(
    service: DualShockService | None = None,
    *,
    max_connections: int = DEFAULT_MAX_WS_CONNECTIONS,
    max_message_bytes: int = MAX_WS_MESSAGE_BYTES,
    send_timeout: float = DEFAULT_WS_SEND_TIMEOUT,
) -> FastAPI:
    svc = service if service is not None else DualShockService()
    app = FastAPI(title="DualShock WebSocket API")
    app.include_router(
        create_ws_router(
            svc,
            max_connections=max_connections,
            max_message_bytes=max_message_bytes,
            send_timeout=send_timeout,
        )
    )
    return app
