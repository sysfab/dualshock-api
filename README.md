# dualshock-api

Python DualShock controller API with high-frequency HTTP, WebSocket, 6-DOF IMU orientation, and an opt-in OLED Web UI.

Requires Python 3.14+ and [uv](https://docs.astral.sh/uv/).

## Install

```bash
uv sync
```

## Python Usage

```python
from dualshock_api import Button, DualShock

controllers = DualShock.detect()
print(controllers)

with DualShock() as ds:
    state = ds.read_state()
    print(state.left_stick, state.buttons[Button.CROSS], state.orientation)
    ds.set_led(0, 128, 255)
    ds.rumble(0.4, 0.8, duration_ms=300)
```

## CLI

```bash
# Detect connected controllers (add --include-dualsense for PS5)
uv run dualshock-api detect

# Serve HTTP + WebSocket on port 8000 (default)
uv run dualshock-api serve

# Serve HTTP only or WebSocket only
uv run dualshock-api serve --mode http --port 8000
uv run dualshock-api serve --mode ws --port 8001

# Split HTTP and WebSocket onto separate ports
uv run dualshock-api serve --mode both --http-port 8000 --ws-port 8001

# Auto-connect and enable the opt-in OLED Web UI (http://127.0.0.1:3000)
uv run dualshock-api serve --web-ui-port 3000 --auto-connect
```

Other useful `serve` flags: `--host`, `--device-index`, `--deadzone`, `--include-dualsense`, `--cors-origin`, `--max-ws-connections`, `--log-level`.

## HTTP API

| Endpoint | Description |
| --- | --- |
| `GET /health` | Server health and connection state |
| `GET /controllers`, `GET /controllers/available`, `POST /controllers/wait` | Controller discovery |
| `POST /controller/connect`, `POST /controller/disconnect`, `GET /controller/status` | Connection lifecycle |
| `GET /controller/state` | Full snapshot (buttons, sticks, triggers, touchpad, IMU, orientation) |
| `GET /controller/buttons`, `GET /controller/axes`, `GET /controller/sticks`, `GET /controller/triggers`, `GET /controller/touchpad` | Granular input reads |
| `GET/PUT /controller/sensors/gyro`, `GET/PUT /controller/sensors/accel`, `GET /controller/orientation`, `POST /controller/orientation/reset` | 6-DOF IMU sensors & orientation |
| `PUT /controller/led`, `POST/DELETE /controller/rumble` | Lightbar LED & haptics |
| `GET /controller/metadata`, `GET /controller/hardware`, `GET /controller/capabilities`, `GET /controller/battery`, `GET/PUT /controller/deadzone`, `GET/PUT /controller/player-index` | Device info & settings |

## WebSocket API (`/ws`)

Send JSON RPC frames `{"id": 1, "action": "...", "params": {...}}` and receive `{"id": 1, "action": "...", "ok": true, "data": ...}`. Call `{"action": "list_actions"}` for the full list of supported actions.

- **High-frequency state streaming**: `{"action": "subscribe", "params": {"hz": 120}}` streams `{"event": "state", "data": ...}` frames up to 1000 Hz (`unsubscribe` to stop).
- **Event-driven mode**: `{"action": "subscribe_events", "params": {"hz": 250, "include_axes": false, "axis_threshold": 0.02}}` emits `connected`, `disconnected`, `button_down`, `button_up`, `touch_down`, `touch_move`, `touch_up`, and optionally `axis_change` events (`unsubscribe_events` to stop).

## Testing

```bash
uv run python -m unittest discover -s tests -v
```
