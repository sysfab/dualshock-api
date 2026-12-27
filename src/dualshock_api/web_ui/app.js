const DEFAULT_ACTIONS = [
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
];

const ACTION_PARAM_HINTS = {
    detect: '{"include_dualsense": false}',
    is_available: '{"include_dualsense": false}',
    wait_for_controller: '{"timeout": 5.0, "poll_interval": 0.1}',
    connect: '{"device_index": null, "deadzone": 0.05}',
    set_deadzone: '{"deadzone": 0.05}',
    set_player_index: '{"player_index": 0}',
    get_button: '{"button": "cross"}',
    get_axis: '{"axis": "left_x", "apply_deadzone": true}',
    get_touchpad: '{"touchpad": 0}',
    set_gyro_enabled: '{"enabled": true}',
    set_accel_enabled: '{"enabled": true}',
    set_led: '{"r": 16, "g": 163, "b": 127}',
    rumble: '{"low_frequency": 0.5, "high_frequency": 0.5, "duration_ms": 300}',
    subscribe: '{"hz": 250}',
    subscribe_events: '{"hz": 250, "include_axes": false, "axis_threshold": 0.02}',
};

const $ = (id) => document.getElementById(id);

const elTransport = $("transport-label");
const elConnPill = $("conn-pill");
const elConnText = $("conn-text");
const elOptDualSense = $("opt-dualsense");
const elDeviceSelect = $("device-select");
const elLiveHz = $("live-hz");
const elInputHz = $("input-hz");
const elBtnStream = $("btn-stream");
const elDeadzone = $("input-deadzone");
const elDeadzoneVal = $("deadzone-val");
const elPlayerIdx = $("input-player-index");
const elOptGyro = $("opt-gyro");
const elOptAccel = $("opt-accel");
const elMetaName = $("meta-name");
const elMetaType = $("meta-type");
const elMetaConnType = $("meta-conn-type");
const elMetaBattery = $("meta-battery");
const elMetaSerial = $("meta-serial");
const elMetaHwVer = $("meta-hw-ver");
const elMetaRates = $("meta-rates");
const elCapLed = $("cap-led");
const elCapRumble = $("cap-rumble");
const elCapGyro = $("cap-gyro");
const elCapAccel = $("cap-accel");
const elDotLeft = $("dot-left");
const elDotRight = $("dot-right");
const elValLeft = $("val-left");
const elValRight = $("val-right");
const elTriggersLabel = $("triggers-label");
const elBarL2 = $("bar-l2");
const elBarR2 = $("bar-r2");
const elButtonsPressed = $("buttons-pressed");
const elGyroStatus = $("gyro-status");
const elAccelStatus = $("accel-status");
const elGyroX = $("gyro-x");
const elGyroY = $("gyro-y");
const elGyroZ = $("gyro-z");
const elAccelX = $("accel-x");
const elAccelY = $("accel-y");
const elAccelZ = $("accel-z");
const elTouchpadInfo = $("touchpad-info");
const elLedColor = $("input-led-color");
const elLedLabel = $("led-label");
const elRumbleLow = $("input-rumble-low");
const elRumbleHigh = $("input-rumble-high");
const elRumbleDur = $("input-rumble-dur");
const elRumbleLabel = $("rumble-label");
const elRumbleDurLabel = $("rumble-dur-label");
const elActionSelect = $("action-select");
const elActionParams = $("action-params");
const elConsoleOut = $("console-out");
const elRpcLatency = $("rpc-latency");

const canvasGyro = $("canvas-gyro");
const canvasAccel = $("canvas-accel");
const canvasTouchpad = $("canvas-touchpad");
const canvasOrientation = $("canvas-orientation");
const elOriStatus = $("ori-status");
const elOriPitch = $("ori-pitch");
const elOriRoll = $("ori-roll");
const elOriYaw = $("ori-yaw");

const btnCells = new Map();
document.querySelectorAll("[data-btn]").forEach((node) => {
    if (node.dataset.btn) btnCells.set(node.dataset.btn, node);
});

let config = { httpUrl: null, wsUrl: null };
let ws = null;
let rpcSeq = 1;
const pendingRpcs = new Map();
let streaming = false;
let httpPollTimer = null;
let latestState = null;
let stateDirty = false;
let frameCount = 0;
let lastHzWindow = performance.now();

const HISTORY_LEN = 120;
const gyroHistory = [];
const accelHistory = [];

function logOutput(title, payload, elapsedMs) {
    const latency = elapsedMs !== undefined ? `${elapsedMs.toFixed(2)} ms` : "";
    const failed = payload?.error || payload?.ok === false;
    const label = [title, failed ? "failed" : "", latency].filter(Boolean).join(" · ");
    elRpcLatency.textContent = label;
    elRpcLatency.classList.toggle("error", Boolean(failed));
    const entry = document.createElement("details");
    const summary = document.createElement("summary");
    summary.textContent = new Date().toLocaleTimeString() + "   " + label;
    summary.classList.toggle("error", Boolean(failed));
    const result = document.createElement("pre");
    result.textContent = JSON.stringify(payload, null, 4);
    if (elConsoleOut.firstChild) elConsoleOut.firstChild.open = false;
    entry.open = true;
    entry.append(summary, result);
    elConsoleOut.prepend(entry);
    elConsoleOut.scrollTop = 0;
    if (elConsoleOut.childElementCount > 50) elConsoleOut.lastChild.remove();
}

function setPillActive(el, active) {
    el.classList.toggle("live", Boolean(active));
}

function populateActions(actions) {
    const prev = elActionSelect.value;
    elActionSelect.innerHTML = "";
    for (const act of actions) {
        const opt = document.createElement("option");
        opt.value = act;
        opt.textContent = act;
        elActionSelect.appendChild(opt);
    }
    if (prev && actions.includes(prev)) {
        elActionSelect.value = prev;
        return;
    } else if (actions.includes("get_metadata")) {
        elActionSelect.value = "get_metadata";
    }
    elActionParams.value = ACTION_PARAM_HINTS[elActionSelect.value] ?? "{}";
}

async function callHttp(action, params = {}) {
    if (!config.httpUrl) {
        throw new Error("HTTP endpoint is not configured");
    }
    const base = config.httpUrl.replace(/\/$/, "");
    let method = "GET";
    let path = "/controller/status";
    let body = undefined;

    switch (action) {
        case "detect":
            path = `/controllers?include_dualsense=${Boolean(params.include_dualsense)}`;
            break;
        case "is_available":
            path = `/controllers/available?include_dualsense=${Boolean(params.include_dualsense)}`;
            break;
        case "wait_for_controller":
            method = "POST";
            path = "/controllers/wait";
            body = params;
            break;
        case "connect":
            method = "POST";
            path = "/controller/connect";
            body = params;
            break;
        case "disconnect":
            method = "POST";
            path = "/controller/disconnect";
            break;
        case "get_status":
            path = "/controller/status";
            break;
        case "get_deadzone":
            path = "/controller/deadzone";
            break;
        case "set_deadzone":
            method = "PUT";
            path = "/controller/deadzone";
            body = { deadzone: params.deadzone };
            break;
        case "get_metadata":
            path = "/controller/metadata";
            break;
        case "get_hardware":
            path = "/controller/hardware";
            break;
        case "get_name":
            path = "/controller/name";
            break;
        case "get_serial":
            path = "/controller/serial";
            break;
        case "get_controller_type":
            path = "/controller/type";
            break;
        case "get_battery_level":
            path = "/controller/battery";
            break;
        case "get_player_index":
            path = "/controller/player-index";
            break;
        case "set_player_index":
            method = "PUT";
            path = "/controller/player-index";
            body = { player_index: params.player_index };
            break;
        case "get_capabilities":
            path = "/controller/capabilities";
            break;
        case "update":
            method = "POST";
            path = "/controller/update";
            break;
        case "read_state":
            path = "/controller/state";
            break;
        case "get_buttons":
            path = `/controller/buttons?refresh=${params.refresh ?? true}`;
            break;
        case "get_button":
            path = `/controller/buttons/${encodeURIComponent(String(params.button ?? "cross"))}`;
            break;
        case "get_axes":
            path = `/controller/axes?apply_deadzone=${params.apply_deadzone ?? true}`;
            break;
        case "get_axis":
            path = `/controller/axes/${encodeURIComponent(String(params.axis ?? "left_x"))}`;
            break;
        case "get_sticks":
            path = "/controller/sticks";
            break;
        case "get_triggers":
            path = "/controller/triggers";
            break;
        case "get_touchpad":
            path = `/controller/touchpad?touchpad=${params.touchpad ?? 0}`;
            break;
        case "set_gyro_enabled":
            method = "PUT";
            path = "/controller/sensors/gyro";
            body = { enabled: Boolean(params.enabled) };
            break;
        case "set_accel_enabled":
            method = "PUT";
            path = "/controller/sensors/accel";
            body = { enabled: Boolean(params.enabled) };
            break;
        case "get_gyro":
            path = "/controller/sensors/gyro";
            break;
        case "get_accel":
            path = "/controller/sensors/accel";
            break;
        case "get_orientation":
            path = "/controller/orientation";
            break;
        case "reset_orientation":
            method = "POST";
            path = "/controller/orientation/reset";
            break;
        case "set_led":
            method = "PUT";
            path = "/controller/led";
            body = { r: params.r, g: params.g, b: params.b };
            break;
        case "rumble":
            method = "POST";
            path = "/controller/rumble";
            body = {
                low_frequency: params.low_frequency,
                high_frequency: params.high_frequency,
                duration_ms: params.duration_ms ?? 300,
            };
            break;
        case "stop_rumble":
            method = "DELETE";
            path = "/controller/rumble";
            break;
        case "list_actions":
            return DEFAULT_ACTIONS;
        default:
            throw new Error(`Action '${action}' requires WebSocket mode`);
    }

    if (["get_button", "get_axes", "get_axis", "get_sticks", "get_triggers", "get_touchpad", "get_gyro", "get_accel"].includes(action)) {
        path += (path.includes("?") ? "&" : "?") + "refresh=" + (params.refresh ?? true);
    }
    if (action === "get_axis") path += "&apply_deadzone=" + (params.apply_deadzone ?? true);

    const res = await fetch(`${base}${path}`, {
        method,
        headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
        body: body !== undefined ? JSON.stringify(body) : undefined,
    });
    const data = await res.json();
    if (!res.ok) {
        throw new Error(data?.detail ?? `HTTP ${res.status}`);
    }
    return data;
}

function callWs(action, params = {}) {
    return new Promise((resolve, reject) => {
        if (!ws || ws.readyState !== WebSocket.OPEN) {
            reject(new Error("WebSocket is not connected"));
            return;
        }
        const id = rpcSeq++;
        pendingRpcs.set(id, { resolve, reject });
        ws.send(JSON.stringify({ id, action, params }));
    });
}

async function rpc(action, params = {}, quiet = false) {
    const t0 = performance.now();
    try {
        const result =
            ws && ws.readyState === WebSocket.OPEN
                ? await callWs(action, params)
                : await callHttp(action, params);
        if (!quiet) {
            logOutput(action, result, performance.now() - t0);
        }
        return result;
    } catch (err) {
        const message = err instanceof Error ? err.message : String(err);
        if (!quiet) {
            logOutput(`${action} (error)`, { error: message }, performance.now() - t0);
        }
        throw err;
    }
}

function pushState(state) {
    latestState = state;
    stateDirty = true;
    if (streaming) frameCount += 1;
}

function drawWaveform(canvas, history, maxAbs) {
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    ctx.strokeStyle = "rgba(255,255,255,0.08)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(0, h / 2);
    ctx.lineTo(w, h / 2);
    ctx.stroke();

    if (history.length < 2) return;

    const channels = [
        ["x", "#ff7878"],
        ["y", "#35d5ad"],
        ["z", "#75aaff"],
    ];

    for (const [axis, color] of channels) {
        ctx.strokeStyle = color;
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        for (let i = 0; i < history.length; i++) {
            const x = (i / (HISTORY_LEN - 1)) * w;
            const norm = Math.max(-1, Math.min(1, history[i][axis] / maxAbs));
            const y = h / 2 - norm * (h * 0.44);
            if (i === 0) ctx.moveTo(x, y);
            else ctx.lineTo(x, y);
        }
        ctx.stroke();
    }
}

function drawTouchpad(fingers) {
    const ctx = canvasTouchpad.getContext("2d");
    if (!ctx) return;
    const w = canvasTouchpad.width;
    const h = canvasTouchpad.height;
    ctx.clearRect(0, 0, w, h);

    ctx.strokeStyle = "rgba(255,255,255,0.06)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(w / 2, 0);
    ctx.lineTo(w / 2, h);
    ctx.moveTo(0, h / 2);
    ctx.lineTo(w, h / 2);
    ctx.stroke();

    let activeCount = 0;
    fingers.forEach((f, idx) => {
        if (!f.active) return;
        activeCount += 1;
        const px = f.x * w;
        const py = f.y * h;
        ctx.beginPath();
        ctx.arc(px, py, 10 + f.pressure * 6, 0, Math.PI * 2);
        ctx.fillStyle = idx === 0 ? "rgba(16, 163, 127, 0.35)" : "rgba(59, 130, 246, 0.35)";
        ctx.fill();
        ctx.strokeStyle = idx === 0 ? "#10a37f" : "#3b82f6";
        ctx.lineWidth = 2;
        ctx.stroke();
    });

    elTouchpadInfo.textContent = `${activeCount} active`;
}

const BOX_VERTS = [
    [-1.4, -0.75, -0.22],
    [1.4, -0.75, -0.22],
    [1.4, 0.75, -0.22],
    [-1.4, 0.75, -0.22],
    [-1.4, -0.75, 0.22],
    [1.4, -0.75, 0.22],
    [1.4, 0.75, 0.22],
    [-1.4, 0.75, 0.22],
    [-0.55, 0.05, 0.23],
    [0.55, 0.05, 0.23],
    [0.55, 0.65, 0.23],
    [-0.55, 0.65, 0.23],
    [-0.45, 0.76, 0.0],
    [0.45, 0.76, 0.0],
];

const BOX_EDGES = [
    [0, 1], [1, 2], [2, 3], [3, 0],
    [4, 5], [5, 6], [6, 7], [7, 4],
    [0, 4], [1, 5], [2, 6], [3, 7],
    [8, 9], [9, 10], [10, 11], [11, 8],
];

function rotateByQuat(v, q0, q1, q2, q3) {
    const vx = v[0];
    const vy = v[1];
    const vz = v[2];
    const tx = 2 * (q2 * vz - q3 * vy);
    const ty = 2 * (q3 * vx - q1 * vz);
    const tz = 2 * (q1 * vy - q2 * vx);
    return [
        vx + q0 * tx + (q2 * tz - q3 * ty),
        vy + q0 * ty + (q3 * tx - q1 * tz),
        vz + q0 * tz + (q1 * ty - q2 * tx),
    ];
}

function drawOrientation(ori) {
    const ctx = canvasOrientation.getContext("2d");
    if (!ctx) return;
    const w = canvasOrientation.width;
    const h = canvasOrientation.height;
    ctx.clearRect(0, 0, w, h);

    elOriStatus.textContent = ori ? "active" : "disabled";
    elOriStatus.classList.toggle("live", Boolean(ori));
    elOriPitch.textContent = `${(ori?.pitch ?? 0).toFixed(1)}°`;
    elOriRoll.textContent = `${(ori?.roll ?? 0).toFixed(1)}°`;
    elOriYaw.textContent = `${(ori?.yaw ?? 0).toFixed(1)}°`;

    const q0 = ori?.qw ?? 1;
    const q1 = ori?.qx ?? 0;
    const q2 = ori?.qy ?? 0;
    const q3 = ori?.qz ?? 0;

    const project = (pt) => {
        const r = rotateByQuat(pt, q0, q1, q2, q3);
        const camY = r[1] * 0.88 - r[2] * 0.47;
        const camZ = r[1] * 0.47 + r[2] * 0.88;
        const scale = 215 / (4.4 - camY);
        return [w / 2 + r[0] * scale, h / 2 - camZ * scale];
    };

    const origin = project([0, 0, 0]);
    for (const [vec, color] of [
        [[1.8, 0, 0], "rgba(239,68,68,0.55)"],
        [[0, 1.4, 0], "rgba(16,163,127,0.55)"],
        [[0, 0, 1.0], "rgba(59,130,246,0.55)"],
    ]) {
        const end = project(vec);
        ctx.strokeStyle = ori ? color : "rgba(255,255,255,0.15)";
        ctx.lineWidth = 1.25;
        ctx.beginPath();
        ctx.moveTo(origin[0], origin[1]);
        ctx.lineTo(end[0], end[1]);
        ctx.stroke();
    }

    const pts = BOX_VERTS.map(project);

    ctx.fillStyle = "rgba(255, 255, 255, 0.04)";
    ctx.beginPath();
    ctx.moveTo(pts[4][0], pts[4][1]);
    ctx.lineTo(pts[5][0], pts[5][1]);
    ctx.lineTo(pts[6][0], pts[6][1]);
    ctx.lineTo(pts[7][0], pts[7][1]);
    ctx.closePath();
    ctx.fill();

    ctx.strokeStyle = ori ? "rgba(243, 243, 245, 0.72)" : "rgba(255, 255, 255, 0.2)";
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    for (const [a, b] of BOX_EDGES) {
        ctx.moveTo(pts[a][0], pts[a][1]);
        ctx.lineTo(pts[b][0], pts[b][1]);
    }
    ctx.stroke();

    ctx.strokeStyle = ori ? "#10a37f" : "rgba(255, 255, 255, 0.35)";
    ctx.lineWidth = 3.5;
    ctx.beginPath();
    ctx.moveTo(pts[12][0], pts[12][1]);
    ctx.lineTo(pts[13][0], pts[13][1]);
    ctx.stroke();
}

function renderSensor(vector, history, canvas, status, values, scale) {
    if (vector) {
        history.push(vector);
        if (history.length > HISTORY_LEN) history.shift();
    } else {
        history.length = 0;
    }
    status.textContent = vector ? "active" : "disabled";
    status.classList.toggle("live", Boolean(vector));
    values.forEach((node, index) => {
        node.textContent = (vector?.["xyz"[index]] ?? 0).toFixed(3);
    });
    drawWaveform(canvas, history, scale);
}

function renderLoop() {
    const now = performance.now();
    if (now - lastHzWindow >= 500) {
        const hz = Math.round((frameCount * 1000) / (now - lastHzWindow));
        elLiveHz.textContent = `${hz} Hz`;
        frameCount = 0;
        lastHzWindow = now;
    }

    if (stateDirty && latestState) {
        stateDirty = false;
        const s = latestState;

        const lx = s.left_stick.x;
        const ly = s.left_stick.y;
        const rx = s.right_stick.x;
        const ry = s.right_stick.y;
        elDotLeft.style.transform = `translate(${lx * 375 - 50}%, ${ly * 375 - 50}%)`;
        elDotRight.style.transform = `translate(${rx * 375 - 50}%, ${ry * 375 - 50}%)`;
        elValLeft.textContent = `L: ${lx.toFixed(2)}, ${ly.toFixed(2)}`;
        elValRight.textContent = `R: ${rx.toFixed(2)}, ${ry.toFixed(2)}`;

        const l2Pct = Math.round(s.l2 * 100);
        const r2Pct = Math.round(s.r2 * 100);
        elBarL2.style.width = `${l2Pct}%`;
        elBarR2.style.width = `${r2Pct}%`;
        elTriggersLabel.textContent = `L2 ${l2Pct}% · R2 ${r2Pct}%`;

        let pressedCount = 0;
        for (const [name, cell] of btnCells) {
            const on = Boolean(s.buttons[name]);
            cell.classList.toggle("active", on);
            if (on) pressedCount += 1;
        }
        elButtonsPressed.textContent = `${pressedCount} pressed`;

        renderSensor(s.gyro, gyroHistory, canvasGyro, elGyroStatus, [elGyroX, elGyroY, elGyroZ], 6);
        renderSensor(s.accel, accelHistory, canvasAccel, elAccelStatus, [elAccelX, elAccelY, elAccelZ], 20);
        drawOrientation(s.orientation ?? null);
        drawTouchpad(s.touchpad ?? []);
    }

    requestAnimationFrame(renderLoop);
}

async function enableAvailableSensors(meta) {
    for (const sensor of ["gyro", "accel"]) {
        if (meta.capabilities[sensor] && !meta.sensors_enabled[sensor]) {
            await rpc("set_" + sensor + "_enabled", { enabled: true }).catch(() => {});
        }
    }
}

async function refreshMetadata(autoActivate = false) {
    try {
        const status = await rpc("get_status", {}, true);
        setPillActive(elConnPill, status.connected);
        elConnText.textContent = status.connected ? "Connected" : "Idle";
        elDeadzone.value = String(status.deadzone);
        elDeadzoneVal.textContent = Number(status.deadzone).toFixed(2);

        document.querySelector(".topbar").classList.toggle("connected", status.connected);
        if (!status.connected) {
            resetStream();
            pushState({ buttons: {}, left_stick: { x: 0, y: 0 }, right_stick: { x: 0, y: 0 }, l2: 0, r2: 0 });
            elMetaName.textContent = "No controller connected";
            elMetaType.textContent = "—";
            elMetaConnType.textContent = "—";
            elMetaBattery.textContent = "Battery: —";
            elMetaSerial.textContent = "Serial: —";
            elMetaHwVer.textContent = "HW: —";
            elMetaRates.textContent = "IMU: —";
            elOptGyro.disabled = true;
            elOptAccel.disabled = true;
            elOptGyro.checked = true;
            elOptAccel.checked = true;
            setPillActive(elCapLed, false);
            setPillActive(elCapRumble, false);
            setPillActive(elCapGyro, false);
            setPillActive(elCapAccel, false);
            return;
        }

        let meta = await rpc("get_metadata", {}, true);
        if (autoActivate) {
            await enableAvailableSensors(meta);
            meta = await rpc("get_metadata", {}, true);
        }
        elOptGyro.disabled = !meta.capabilities.gyro;
        elOptAccel.disabled = !meta.capabilities.accel;
        elMetaName.textContent = meta.name;
        elMetaType.textContent = String(meta.controller_type).toUpperCase();
        if (meta.hardware) {
            elMetaConnType.textContent = String(meta.hardware.connection_type).toUpperCase();
            const fw = Number(meta.hardware.firmware_version || 0).toString(16);
            const pv = Number(meta.hardware.product_version || 0).toString(16);
            elMetaHwVer.textContent = `FW 0x${fw} · HW 0x${pv}`;
        }
        elMetaBattery.textContent = `Battery: ${meta.battery_level}`;
        elMetaSerial.textContent = `Serial: ${meta.serial ?? "n/a"}`;
        if (meta.sensor_rates_hz) {
            elMetaRates.textContent = `IMU: ${Math.round(meta.sensor_rates_hz.gyro)} Hz`;
        }
        elPlayerIdx.value = String(meta.player_index);
        elOptGyro.checked = Boolean(meta.sensors_enabled?.gyro);
        elOptAccel.checked = Boolean(meta.sensors_enabled?.accel);
        setPillActive(elCapLed, meta.capabilities.led);
        setPillActive(elCapRumble, meta.capabilities.rumble);
        setPillActive(elCapGyro, meta.capabilities.gyro);
        setPillActive(elCapAccel, meta.capabilities.accel);

        if (autoActivate && !streaming) await setStream(true);
    } catch {
        setPillActive(elConnPill, false);
        elConnText.textContent = "Offline";
    }
}

async function refreshDevices() {
    const res = await rpc("detect", { include_dualsense: elOptDualSense.checked });
    const list = Array.isArray(res) ? res : (res?.controllers ?? []);
    elDeviceSelect.innerHTML = '<option value="">Auto (first detected)</option>';
    for (const item of list) {
        const opt = document.createElement("option");
        opt.value = String(item.device_index);
        opt.textContent = `[${item.device_index}] ${item.name} (${item.controller_type})`;
        elDeviceSelect.appendChild(opt);
    }
}

let streamVersion = 0;
let initialized = false;

function resetStream() {
    streamVersion++;
    clearTimeout(httpPollTimer);
    httpPollTimer = null;
    streaming = false;
    frameCount = 0;
    lastHzWindow = performance.now();
    elLiveHz.classList.remove("live");
    elLiveHz.textContent = "0 Hz";
    elBtnStream.textContent = "Stream";
}

function selectRate(hz) {
    elInputHz.value = hz;
    document.querySelectorAll(".hz-btn").forEach((button) => {
        button.classList.toggle("active", Number(button.dataset.hz) === hz);
    });
}

async function setStream(start, hz = Number(elInputHz.value)) {
    if (start && !(typeof hz === "number" && hz > 0 && hz <= 1000)) {
        logOutput("subscribe", { error: "Enter a rate above 0 and up to 1000 Hz." });
        return;
    }
    resetStream();
    const version = streamVersion;
    if (ws?.readyState === WebSocket.OPEN) {
        try {
            await rpc(start ? "subscribe" : "unsubscribe", start ? { hz } : {});
        } catch {
            return;
        }
    } else if (config.httpUrl) {
        logOutput(start ? "subscribe" : "unsubscribe", { polling: start, hz });
    } else {
        logOutput("Stream", { error: "No API connection" });
        return;
    }
    if (!start || version !== streamVersion) return;
    selectRate(hz);
    streaming = true;
    elLiveHz.classList.add("live");
    elBtnStream.textContent = "Stop";
    if (ws?.readyState === WebSocket.OPEN) return;

    async function poll() {
        const started = performance.now();
        try {
            const state = await callHttp("read_state");
            if (version !== streamVersion) return;
            pushState(state);
            httpPollTimer = setTimeout(poll, Math.max(0, 1000 / hz - (performance.now() - started)));
        } catch (err) {
            if (version !== streamVersion) return;
            resetStream();
            logOutput("Polling", { error: err.message });
            refreshMetadata();
        }
    }
    httpPollTimer = setTimeout(poll, 0);
}

async function initializeController() {
    await refreshMetadata(true);
    initialized = elConnText.textContent !== "Offline";
    await refreshDevices().catch(() => {});
}

function connectSocket() {
    if (!config.wsUrl) return;
    ws = new WebSocket(config.wsUrl);
    ws.addEventListener("open", async () => {
        elTransport.textContent = "WebSocket";
        const resume = streaming;
        resetStream();
        if (resume) await setStream(true);
        try {
            const actions = await rpc("list_actions", {}, true);
            if (Array.isArray(actions)) populateActions(actions);
        } catch {
            populateActions(DEFAULT_ACTIONS);
        }
        if (!initialized) await initializeController();
        else await refreshMetadata();
    });

    ws.addEventListener("message", (evt) => {
        const msg = JSON.parse(String(evt.data));
        if (msg.event === "state" && msg.data) {
            pushState(msg.data);
            return;
        }
        if (msg.event === "error") {
            logOutput("Stream", { error: msg.error });
            resetStream();
            refreshMetadata();
            return;
        }
        if (msg.event && msg.event !== "state") {
            logOutput(`event:${msg.event}`, msg.data ?? msg);
            if (msg.event === "connected" || msg.event === "disconnected") {
                refreshMetadata();
            }
            return;
        }
        if (typeof msg.id === "number" && pendingRpcs.has(msg.id)) {
            const pending = pendingRpcs.get(msg.id);
            pendingRpcs.delete(msg.id);
            if (msg.ok) pending.resolve(msg.data);
            else pending.reject(new Error(msg.error?.message ?? "RPC error"));
        }
    });

    ws.addEventListener("close", () => {
        for (const p of pendingRpcs.values()) {
            p.reject(new Error("WebSocket disconnected"));
        }
        pendingRpcs.clear();
        elTransport.textContent = config.httpUrl ? "HTTP" : "Reconnecting…";
        if (!config.httpUrl) {
            initialized = false;
            resetStream();
            setPillActive(elConnPill, false);
            elConnText.textContent = "Offline";
        } else if (!initialized) {
            initializeController();
        } else if (streaming && httpPollTimer === null) {
            setStream(true);
        }
        window.setTimeout(connectSocket, 1500);
    });
}

function hexToRgb(hex) {
    const clean = hex.replace("#", "");
    return [
        parseInt(clean.slice(0, 2), 16) || 0,
        parseInt(clean.slice(2, 4), 16) || 0,
        parseInt(clean.slice(4, 6), 16) || 0,
    ];
}

function bindEvents() {
    $("btn-detect").addEventListener("click", () => {
        refreshDevices().catch(() => {});
    });

    $("btn-wait").addEventListener("click", async () => {
        await rpc("wait_for_controller", {
            timeout: 5.0,
            poll_interval: 0.1,
            include_dualsense: elOptDualSense.checked,
        }).catch(() => {});
        await refreshDevices().catch(() => {});
    });

    $("btn-connect").addEventListener("click", async () => {
        const idxRaw = elDeviceSelect.value;
        const connected = await rpc("connect", {
            device_index: idxRaw === "" ? null : Number(idxRaw),
            deadzone: Number(elDeadzone.value),
            include_dualsense: elOptDualSense.checked,
        }).catch(() => {});
        await refreshMetadata(Boolean(connected));
    });

    $("btn-disconnect").addEventListener("click", async () => {
        if (streaming) await setStream(false);
        await rpc("disconnect").catch(() => {});
        await refreshMetadata();
    });

    function changeRate(hz) {
        selectRate(hz);
        if (streaming) setStream(true, hz);
    }

    document.querySelectorAll(".hz-btn").forEach((btn) => {
        btn.addEventListener("click", () => changeRate(Number(btn.dataset.hz)));
    });
    elInputHz.addEventListener("change", () => changeRate(Number(elInputHz.value)));
    elBtnStream.addEventListener("click", () => setStream(!streaming));

    $("btn-update").addEventListener("click", () => {
        rpc("update").catch(() => {});
    });

    $("btn-read-state").addEventListener("click", async () => {
        try {
            const state = await rpc("read_state");
            pushState(state);
        } catch {}
    });

    elDeadzone.addEventListener("input", () => {
        elDeadzoneVal.textContent = Number(elDeadzone.value).toFixed(2);
    });
    elDeadzone.addEventListener("change", () => {
        rpc("set_deadzone", { deadzone: Number(elDeadzone.value) }).catch(() => {});
    });

    $("btn-set-player").addEventListener("click", () => {
        rpc("set_player_index", { player_index: Number(elPlayerIdx.value) }).catch(() => {});
    });

    for (const [sensor, input] of [["gyro", elOptGyro], ["accel", elOptAccel]]) {
        input.addEventListener("change", async () => {
            await rpc("set_" + sensor + "_enabled", { enabled: input.checked }).catch(() => {});
            await refreshMetadata();
        });
    }

    elLedColor.addEventListener("input", () => {
        const [r, g, b] = hexToRgb(elLedColor.value);
        elLedLabel.textContent = `RGB(${r}, ${g}, ${b})`;
    });
    $("btn-set-led").addEventListener("click", () => {
        const [r, g, b] = hexToRgb(elLedColor.value);
        rpc("set_led", { r, g, b }).catch(() => {});
    });

    document.querySelectorAll(".swatch").forEach((sw) => {
        sw.addEventListener("click", () => {
            const r = Number(sw.dataset.r ?? 0);
            const g = Number(sw.dataset.g ?? 0);
            const b = Number(sw.dataset.b ?? 0);
            elLedColor.value = "#" + [r, g, b].map(value => value.toString(16).padStart(2, "0")).join("");
            elLedLabel.textContent = `RGB(${r}, ${g}, ${b})`;
            rpc("set_led", { r, g, b }).catch(() => {});
        });
    });

    const syncRumbleLabels = () => {
        const lo = Math.round(Number(elRumbleLow.value) * 100);
        const hi = Math.round(Number(elRumbleHigh.value) * 100);
        elRumbleLabel.textContent = `${lo}% / ${hi}%`;
        elRumbleDurLabel.textContent = `${elRumbleDur.value} ms`;
    };
    elRumbleLow.addEventListener("input", syncRumbleLabels);
    elRumbleHigh.addEventListener("input", syncRumbleLabels);
    elRumbleDur.addEventListener("input", syncRumbleLabels);

    $("btn-rumble").addEventListener("click", () => {
        rpc("rumble", {
            low_frequency: Number(elRumbleLow.value),
            high_frequency: Number(elRumbleHigh.value),
            duration_ms: Number(elRumbleDur.value),
        }).catch(() => {});
    });

    $("btn-stop-rumble").addEventListener("click", () => {
        rpc("stop_rumble").catch(() => {});
    });

    $("btn-reset-orientation").addEventListener("click", () => {
        rpc("reset_orientation").catch(() => {});
    });

    elActionSelect.addEventListener("change", () => {
        elActionParams.value = ACTION_PARAM_HINTS[elActionSelect.value] ?? "{}";
    });

    $("clear").addEventListener("click", () => {
        elConsoleOut.replaceChildren();
        elRpcLatency.textContent = "View activity";
        elRpcLatency.classList.remove("error");
    });

    $("composer").addEventListener("submit", async (event) => {
        event.preventDefault();
        const action = elActionSelect.value;
        let params;
        try {
            params = JSON.parse(elActionParams.value || "{}");
            if (!params || Array.isArray(params) || typeof params !== "object") {
                throw new Error("Parameters must be a JSON object");
            }
        } catch (err) {
            logOutput(action, { error: err.message });
            $("activity").scrollIntoView({ block: "start" });
            return;
        }
        if (action === "subscribe") {
            await setStream(true, params.hz ?? 30);
        } else if (action === "unsubscribe") {
            await setStream(false);
        } else {
            if (action === "disconnect" && streaming) await setStream(false);
            const result = await rpc(action, params).catch(() => undefined);
            if (action === "read_state" && result) pushState(result);
            if (["connect", "disconnect", "set_gyro_enabled", "set_accel_enabled", "set_deadzone", "set_player_index", "get_metadata", "get_status"].includes(action)) {
                await refreshMetadata(action === "connect" && result !== undefined);
            }
        }
        $("activity").scrollIntoView({ block: "start" });
    });
}

async function init() {
    populateActions(DEFAULT_ACTIONS);
    bindEvents();
    requestAnimationFrame(renderLoop);

    try {
        const res = await fetch("/ui-config.json");
        if (!res.ok) throw new Error("Configuration unavailable");
        config = await res.json();
    } catch {
        const host = window.location.hostname || "127.0.0.1";
        config = {
            httpUrl: `http://${host}:8000`,
            wsUrl: `ws://${host}:8000/ws`,
        };
    }

    if (config.wsUrl) {
        connectSocket();
    } else if (config.httpUrl) {
        elTransport.textContent = "HTTP only";
        await initializeController();
    } else {
        elTransport.textContent = "No API configured";
    }
}

init();
