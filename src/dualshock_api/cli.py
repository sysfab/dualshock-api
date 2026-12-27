import argparse
import asyncio
import math
import sys
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Literal

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .dualshock import DualShock
from .http_api import create_http_router
from .service import DualShockService
from .types import DualShockError
from .web_ui_server import create_web_ui_app
from .ws_api import DEFAULT_MAX_WS_CONNECTIONS, create_ws_router

ServerMode = Literal["http", "ws", "both"]
DEFAULT_WEB_UI_PORT = 3000


def _validate_port(port: int, name: str) -> int:
    if isinstance(port, bool) or not 1 <= port <= 65535:
        raise ValueError(f"{name} must be between 1 and 65535")
    return port


def _client_host(host: str) -> str:
    return "127.0.0.1" if host in ("0.0.0.0", "::", "") else host


def create_app(
    mode: ServerMode = "both",
    service: DualShockService | None = None,
    *,
    close_on_shutdown: bool = True,
    cors_origins: Sequence[str] | None = None,
    max_ws_connections: int = DEFAULT_MAX_WS_CONNECTIONS,
) -> FastAPI:
    svc = service if service is not None else DualShockService()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            if close_on_shutdown:
                svc.close()

    if mode == "http":
        app = FastAPI(title="DualShock HTTP API", lifespan=lifespan)
        app.include_router(create_http_router(svc))
    elif mode == "ws":
        app = FastAPI(title="DualShock WebSocket API", lifespan=lifespan)
        app.include_router(create_ws_router(svc, max_connections=max_ws_connections))
    elif mode == "both":
        app = FastAPI(title="DualShock HTTP & WebSocket API", lifespan=lifespan)
        app.include_router(create_http_router(svc))
        app.include_router(create_ws_router(svc, max_connections=max_ws_connections))
    else:
        raise ValueError(f"Unsupported mode: {mode}")

    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(cors_origins),
            allow_methods=["*"],
            allow_headers=["*"],
        )

    return app


async def _serve_servers(
    service: DualShockService,
    servers: list[uvicorn.Server],
) -> None:
    tasks = [asyncio.create_task(s.serve()) for s in servers]
    try:
        done, pending = await asyncio.wait(
            tasks,
            return_when=asyncio.FIRST_COMPLETED,
        )
        for s in servers:
            s.should_exit = True
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        for task in done:
            exc = task.exception()
            if exc is not None:
                raise exc
    finally:
        service.close()


def _merge_cors_origins(
    cors_origins: Sequence[str] | None,
    *,
    host: str,
    web_ui_port: int | None,
) -> list[str] | None:
    origins = list(cors_origins) if cors_origins else []
    if web_ui_port is not None:
        client_host = _client_host(host)
        for candidate in (
            f"http://{client_host}:{web_ui_port}",
            f"http://localhost:{web_ui_port}",
            f"http://127.0.0.1:{web_ui_port}",
        ):
            if candidate not in origins:
                origins.append(candidate)
    return origins or None


def run_server(
    *,
    mode: ServerMode = "both",
    host: str = "127.0.0.1",
    port: int = 8000,
    http_port: int | None = None,
    ws_port: int | None = None,
    web_ui: bool = False,
    web_ui_port: int | None = None,
    auto_connect: bool = False,
    device_index: int | None = None,
    deadzone: float = 0.05,
    include_dualsense: bool = False,
    log_level: str = "info",
    cors_origins: Sequence[str] | None = None,
    max_ws_connections: int = DEFAULT_MAX_WS_CONNECTIONS,
) -> None:
    _validate_port(port, "port")
    if http_port is not None:
        _validate_port(http_port, "http_port")
    if ws_port is not None:
        _validate_port(ws_port, "ws_port")

    enable_web_ui = web_ui or web_ui_port is not None
    resolved_web_ui_port = (
        _validate_port(
            web_ui_port if web_ui_port is not None else DEFAULT_WEB_UI_PORT,
            "web_ui_port",
        )
        if enable_web_ui
        else None
    )

    if not math.isfinite(deadzone) or not 0.0 <= deadzone < 1.0:
        raise ValueError("deadzone must be a finite number in [0.0, 1.0)")
    if max_ws_connections < 1:
        raise ValueError("max_ws_connections must be >= 1")

    service = DualShockService(
        deadzone=deadzone,
        include_dualsense=include_dualsense,
    )

    if auto_connect:
        service.connect(device_index=device_index)

    effective_cors = _merge_cors_origins(
        cors_origins,
        host=host,
        web_ui_port=resolved_web_ui_port,
    )

    resolved_http_port = (
        (http_port if http_port is not None else port)
        if mode in ("http", "both")
        else None
    )
    resolved_ws_port = (
        (ws_port if ws_port is not None else port) if mode in ("ws", "both") else None
    )

    if resolved_web_ui_port is not None and resolved_web_ui_port in (
        resolved_http_port,
        resolved_ws_port,
    ):
        raise ValueError("web_ui_port must differ from HTTP/WebSocket API port")

    if not enable_web_ui:
        if mode == "http":
            app = create_app("http", service, cors_origins=effective_cors)
            uvicorn.run(
                app,
                host=host,
                port=resolved_http_port or port,
                log_level=log_level,
                access_log=False,
            )
            return

        if mode == "ws":
            app = create_app(
                "ws",
                service,
                cors_origins=effective_cors,
                max_ws_connections=max_ws_connections,
            )
            uvicorn.run(
                app,
                host=host,
                port=resolved_ws_port or port,
                log_level=log_level,
                access_log=False,
            )
            return

        if resolved_http_port == resolved_ws_port:
            app = create_app(
                "both",
                service,
                cors_origins=effective_cors,
                max_ws_connections=max_ws_connections,
            )
            uvicorn.run(
                app,
                host=host,
                port=resolved_http_port or port,
                log_level=log_level,
                access_log=False,
            )
            return

    servers: list[uvicorn.Server] = []
    if mode == "both" and resolved_http_port == resolved_ws_port:
        api_app = create_app(
            "both",
            service,
            close_on_shutdown=False,
            cors_origins=effective_cors,
            max_ws_connections=max_ws_connections,
        )
        servers.append(
            uvicorn.Server(
                uvicorn.Config(
                    api_app,
                    host=host,
                    port=resolved_http_port or port,
                    log_level=log_level,
                    access_log=False,
                )
            )
        )
    else:
        if resolved_http_port is not None:
            http_app = create_app(
                "http",
                service,
                close_on_shutdown=False,
                cors_origins=effective_cors,
            )
            servers.append(
                uvicorn.Server(
                    uvicorn.Config(
                        http_app,
                        host=host,
                        port=resolved_http_port,
                        log_level=log_level,
                        access_log=False,
                    )
                )
            )
        if resolved_ws_port is not None:
            ws_app = create_app(
                "ws",
                service,
                close_on_shutdown=False,
                cors_origins=effective_cors,
                max_ws_connections=max_ws_connections,
            )
            servers.append(
                uvicorn.Server(
                    uvicorn.Config(
                        ws_app,
                        host=host,
                        port=resolved_ws_port,
                        log_level=log_level,
                        access_log=False,
                    )
                )
            )

    if resolved_web_ui_port is not None:
        client_host = _client_host(host)
        http_url = (
            f"http://{client_host}:{resolved_http_port}"
            if resolved_http_port is not None
            else None
        )
        ws_url = (
            f"ws://{client_host}:{resolved_ws_port}/ws"
            if resolved_ws_port is not None
            else None
        )
        ui_app = create_web_ui_app(http_url=http_url, ws_url=ws_url)
        servers.append(
            uvicorn.Server(
                uvicorn.Config(
                    ui_app,
                    host=host,
                    port=resolved_web_ui_port,
                    log_level=log_level,
                    access_log=False,
                )
            )
        )

    asyncio.run(_serve_servers(service, servers))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dualshock-api",
        description="DualShock controller detection and HTTP/WebSocket API server.",
    )
    subparsers = parser.add_subparsers(dest="command")

    detect_parser = subparsers.add_parser(
        "detect",
        help="List connected DualShock controllers.",
    )
    detect_parser.add_argument(
        "--include-dualsense",
        action="store_true",
        help="Also include DualSense (PS5) controllers.",
    )

    serve_parser = subparsers.add_parser(
        "serve",
        help="Launch the HTTP API, WebSocket API, or both.",
    )
    serve_parser.add_argument(
        "-m",
        "--mode",
        choices=("http", "ws", "both"),
        default="both",
        help="Transport to serve: http, ws, or both (default: both).",
    )
    serve_parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Bind host address (default: 127.0.0.1).",
    )
    serve_parser.add_argument(
        "-p",
        "--port",
        type=int,
        default=8000,
        help="Port to bind when serving a single transport or both together (default: 8000).",
    )
    serve_parser.add_argument(
        "--http-port",
        type=int,
        default=None,
        help="Override HTTP port (allows splitting HTTP and WebSocket onto separate ports in 'both' mode).",
    )
    serve_parser.add_argument(
        "--ws-port",
        type=int,
        default=None,
        help="Override WebSocket port (allows splitting HTTP and WebSocket onto separate ports in 'both' mode).",
    )
    serve_parser.add_argument(
        "--web-ui",
        action="store_true",
        help="Enable the opt-in OLED web UI server.",
    )
    serve_parser.add_argument(
        "--web-ui-port",
        type=int,
        default=None,
        help=f"Port for the opt-in web UI server (implies --web-ui; default: {DEFAULT_WEB_UI_PORT}).",
    )
    serve_parser.add_argument(
        "--auto-connect",
        action="store_true",
        help="Connect to a DualShock controller automatically on startup.",
    )
    serve_parser.add_argument(
        "--device-index",
        type=int,
        default=None,
        help="Specific controller device index to connect when --auto-connect is set.",
    )
    serve_parser.add_argument(
        "--deadzone",
        type=float,
        default=0.05,
        help="Stick/trigger deadzone in [0.0, 1.0) (default: 0.05).",
    )
    serve_parser.add_argument(
        "--include-dualsense",
        action="store_true",
        help="Also allow DualSense (PS5) controllers.",
    )
    serve_parser.add_argument(
        "--cors-origin",
        action="append",
        dest="cors_origins",
        default=None,
        help="Allowed CORS origin (repeatable).",
    )
    serve_parser.add_argument(
        "--max-ws-connections",
        type=int,
        default=DEFAULT_MAX_WS_CONNECTIONS,
        help=f"Maximum concurrent WebSocket clients (default: {DEFAULT_MAX_WS_CONNECTIONS}).",
    )
    serve_parser.add_argument(
        "--log-level",
        choices=("critical", "error", "warning", "info", "debug"),
        default="info",
        help="Uvicorn log level (default: info).",
    )

    return parser


def _cmd_detect(include_dualsense: bool) -> int:
    controllers = DualShock.detect(include_dualsense=include_dualsense)
    if not controllers:
        print("No DualShock controller detected.")
        return 0

    for info in controllers:
        print(
            f"[{info.device_index}] {info.name} "
            f"({info.controller_type.value}, "
            f"vid=0x{info.vendor_id:04x}, pid=0x{info.product_id:04x})"
        )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command is None:
        parser.print_help()
        return 0

    try:
        if args.command == "detect":
            return _cmd_detect(args.include_dualsense)

        if args.command == "serve":
            run_server(
                mode=args.mode,
                host=args.host,
                port=args.port,
                http_port=args.http_port,
                ws_port=args.ws_port,
                web_ui=args.web_ui,
                web_ui_port=args.web_ui_port,
                auto_connect=args.auto_connect,
                device_index=args.device_index,
                deadzone=args.deadzone,
                include_dualsense=args.include_dualsense,
                log_level=args.log_level,
                cors_origins=args.cors_origins,
                max_ws_connections=args.max_ws_connections,
            )
            return 0
    except KeyboardInterrupt:
        return 0
    except (DualShockError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    parser.print_help()
    return 1
