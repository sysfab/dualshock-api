from pathlib import Path

import orjson
from fastapi import FastAPI, Response
from fastapi.staticfiles import StaticFiles

DEFAULT_WEB_UI_DIR = Path(__file__).resolve().parent / "web_ui"


def create_web_ui_app(
    *,
    http_url: str | None = None,
    ws_url: str | None = None,
    static_dir: Path | None = None,
) -> FastAPI:
    ui_dir = static_dir if static_dir is not None else DEFAULT_WEB_UI_DIR
    if not ui_dir.is_dir():
        raise FileNotFoundError(f"Web UI directory not found: {ui_dir}")

    payload = orjson.dumps({"httpUrl": http_url, "wsUrl": ws_url})
    app = FastAPI(title="DualShock Web UI")

    @app.get("/ui-config.json")
    async def ui_config() -> Response:
        return Response(content=payload, media_type="application/json")

    app.mount("/", StaticFiles(directory=str(ui_dir), html=True), name="web-ui")
    return app
