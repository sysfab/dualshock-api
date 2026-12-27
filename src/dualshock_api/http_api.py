import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import orjson
from fastapi import APIRouter, FastAPI, HTTPException, Response
from pydantic import BaseModel

from .service import DualShockService
from .types import (
    DualShockConnectionError,
    DualShockError,
    DualShockNotFoundError,
)


class WaitRequest(BaseModel):
    timeout: float | None = None
    poll_interval: float = 0.1
    include_dualsense: bool = False


class ConnectRequest(BaseModel):
    device_index: int | None = None
    deadzone: float | None = None
    include_dualsense: bool | None = None


class DeadzoneRequest(BaseModel):
    deadzone: float


class PlayerIndexRequest(BaseModel):
    player_index: int


class SensorToggleRequest(BaseModel):
    enabled: bool


class LedRequest(BaseModel):
    r: int
    g: int
    b: int


class RumbleRequest(BaseModel):
    low_frequency: float
    high_frequency: float
    duration_ms: int = 500


def _json(data: Any) -> Response:
    return Response(content=orjson.dumps(data), media_type="application/json")


@contextmanager
def _map_errors() -> Iterator[None]:
    try:
        yield
    except DualShockNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DualShockConnectionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except DualShockError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


def create_http_router(service: DualShockService) -> APIRouter:
    router = APIRouter()

    @router.get("/health")
    async def health() -> Response:
        return _json({"status": "ok", "connected": service.controller.is_connected})

    @router.get("/controllers")
    async def list_controllers(include_dualsense: bool = False) -> Response:
        with _map_errors():
            return _json(
                {"controllers": service.detect(include_dualsense=include_dualsense)}
            )

    @router.get("/controllers/available")
    async def controllers_available(include_dualsense: bool = False) -> Response:
        with _map_errors():
            return _json(
                {"available": service.is_available(include_dualsense=include_dualsense)}
            )

    @router.post("/controllers/wait")
    async def wait_for_controller(payload: WaitRequest | None = None) -> Response:
        req = payload if payload is not None else WaitRequest()
        with _map_errors():
            data = await asyncio.to_thread(
                service.wait_for_controller,
                timeout=req.timeout,
                poll_interval=req.poll_interval,
                include_dualsense=req.include_dualsense,
            )
            return _json(data)

    @router.post("/controller/connect")
    async def connect_controller(payload: ConnectRequest | None = None) -> Response:
        req = payload if payload is not None else ConnectRequest()
        with _map_errors():
            return _json(
                service.connect(
                    device_index=req.device_index,
                    deadzone=req.deadzone,
                    include_dualsense=req.include_dualsense,
                )
            )

    @router.post("/controller/disconnect")
    async def disconnect_controller() -> Response:
        with _map_errors():
            return _json(service.close())

    @router.get("/controller/status")
    async def get_status() -> Response:
        with _map_errors():
            return _json(service.get_status())

    @router.get("/controller/deadzone")
    async def get_deadzone() -> Response:
        with _map_errors():
            return _json({"deadzone": service.get_deadzone()})

    @router.put("/controller/deadzone")
    async def set_deadzone(payload: DeadzoneRequest) -> Response:
        with _map_errors():
            return _json({"deadzone": service.set_deadzone(payload.deadzone)})

    @router.get("/controller/metadata")
    async def get_metadata() -> Response:
        with _map_errors():
            return _json(service.get_metadata())

    @router.get("/controller/hardware")
    async def get_hardware() -> Response:
        with _map_errors():
            return _json(service.get_hardware_metadata())

    @router.get("/controller/name")
    async def get_name() -> Response:
        with _map_errors():
            return _json({"name": service.get_name()})

    @router.get("/controller/serial")
    async def get_serial() -> Response:
        with _map_errors():
            return _json({"serial": service.get_serial()})

    @router.get("/controller/type")
    async def get_type() -> Response:
        with _map_errors():
            return _json({"controller_type": service.get_controller_type()})

    @router.get("/controller/battery")
    async def get_battery() -> Response:
        with _map_errors():
            return _json({"battery_level": service.get_battery_level()})

    @router.get("/controller/player-index")
    async def get_player_index() -> Response:
        with _map_errors():
            return _json({"player_index": service.get_player_index()})

    @router.put("/controller/player-index")
    async def set_player_index(payload: PlayerIndexRequest) -> Response:
        with _map_errors():
            return _json(
                {"player_index": service.set_player_index(payload.player_index)}
            )

    @router.get("/controller/capabilities")
    async def get_capabilities() -> Response:
        with _map_errors():
            return _json(service.get_capabilities())

    @router.post("/controller/update")
    async def update_controller() -> Response:
        with _map_errors():
            service.update()
            return _json({"ok": True})

    @router.get("/controller/state")
    async def get_state() -> Response:
        with _map_errors():
            return Response(
                content=service.read_state_json(), media_type="application/json"
            )

    @router.get("/controller/buttons")
    async def get_buttons(refresh: bool = True) -> Response:
        with _map_errors():
            return _json(service.get_buttons(refresh=refresh))

    @router.get("/controller/buttons/{button}")
    async def get_button(button: str, refresh: bool = True) -> Response:
        with _map_errors():
            return _json(service.get_button(button, refresh=refresh))

    @router.get("/controller/axes")
    async def get_axes(apply_deadzone: bool = True, refresh: bool = True) -> Response:
        with _map_errors():
            return _json(
                service.get_axes(apply_deadzone=apply_deadzone, refresh=refresh)
            )

    @router.get("/controller/axes/{axis}")
    async def get_axis(
        axis: str, apply_deadzone: bool = True, refresh: bool = True
    ) -> Response:
        with _map_errors():
            return _json(
                service.get_axis(axis, apply_deadzone=apply_deadzone, refresh=refresh)
            )

    @router.get("/controller/sticks")
    async def get_sticks(refresh: bool = True) -> Response:
        with _map_errors():
            return _json(service.get_sticks(refresh=refresh))

    @router.get("/controller/triggers")
    async def get_triggers(refresh: bool = True) -> Response:
        with _map_errors():
            return _json(service.get_triggers(refresh=refresh))

    @router.get("/controller/touchpad")
    async def get_touchpad(touchpad: int = 0, refresh: bool = True) -> Response:
        with _map_errors():
            if touchpad < 0:
                raise ValueError("touchpad must be >= 0")
            return _json(service.get_touchpad(touchpad=touchpad, refresh=refresh))

    @router.get("/controller/sensors/gyro")
    async def get_gyro(refresh: bool = True) -> Response:
        with _map_errors():
            return _json({"gyro": service.get_gyro(refresh=refresh)})

    @router.put("/controller/sensors/gyro")
    async def set_gyro_enabled(payload: SensorToggleRequest) -> Response:
        with _map_errors():
            return _json(service.set_gyro_enabled(payload.enabled))

    @router.get("/controller/sensors/accel")
    async def get_accel(refresh: bool = True) -> Response:
        with _map_errors():
            return _json({"accel": service.get_accel(refresh=refresh)})

    @router.put("/controller/sensors/accel")
    async def set_accel_enabled(payload: SensorToggleRequest) -> Response:
        with _map_errors():
            return _json(service.set_accel_enabled(payload.enabled))

    @router.get("/controller/orientation")
    async def get_orientation(refresh: bool = True) -> Response:
        with _map_errors():
            return _json({"orientation": service.get_orientation(refresh=refresh)})

    @router.post("/controller/orientation/reset")
    async def reset_orientation() -> Response:
        with _map_errors():
            return _json(service.reset_orientation())

    @router.put("/controller/led")
    async def set_led(payload: LedRequest) -> Response:
        with _map_errors():
            return _json(service.set_led(payload.r, payload.g, payload.b))

    @router.post("/controller/rumble")
    async def rumble(payload: RumbleRequest) -> Response:
        with _map_errors():
            return _json(
                service.rumble(
                    payload.low_frequency,
                    payload.high_frequency,
                    payload.duration_ms,
                )
            )

    @router.delete("/controller/rumble")
    async def stop_rumble() -> Response:
        with _map_errors():
            return _json(service.stop_rumble())

    return router


def create_http_app(service: DualShockService | None = None) -> FastAPI:
    svc = service if service is not None else DualShockService()
    app = FastAPI(title="DualShock API")
    app.state.service = svc
    app.include_router(create_http_router(svc))
    return app
