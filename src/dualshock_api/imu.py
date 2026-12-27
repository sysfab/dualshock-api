import math
import time
from typing import Any

from .types import Orientation

_RAD_TO_DEG = 180.0 / math.pi


class OrientationFilter:
    __slots__ = ("_beta", "_initialized", "_last_ts", "_qw", "_qx", "_qy", "_qz")

    def __init__(self, *, beta: float = 0.12) -> None:
        self._beta = beta
        self._qw = 1.0
        self._qx = 0.0
        self._qy = 0.0
        self._qz = 0.0
        self._last_ts: float | None = None
        self._initialized = False

    def reset(self) -> None:
        self._qw = 1.0
        self._qx = 0.0
        self._qy = 0.0
        self._qz = 0.0
        self._last_ts = None
        self._initialized = False

    @staticmethod
    def _euler_deg(
        q0: float, q1: float, q2: float, q3: float
    ) -> tuple[float, float, float]:
        sin_p = 2.0 * (q0 * q1 + q2 * q3)
        cos_p = 1.0 - 2.0 * (q1 * q1 + q2 * q2)
        pitch = math.atan2(sin_p, cos_p) * _RAD_TO_DEG

        sin_r = 2.0 * (q0 * q2 - q3 * q1)
        if sin_r >= 1.0:
            roll = 90.0
        elif sin_r <= -1.0:
            roll = -90.0
        else:
            roll = math.asin(sin_r) * _RAD_TO_DEG

        sin_y = 2.0 * (q0 * q3 + q1 * q2)
        cos_y = 1.0 - 2.0 * (q2 * q2 + q3 * q3)
        yaw = math.atan2(sin_y, cos_y) * _RAD_TO_DEG
        return (pitch, roll, yaw)

    def _step(
        self,
        gx: float,
        gy: float,
        gz: float,
        ax: float,
        ay: float,
        az: float,
        now: float | None = None,
    ) -> tuple[float, float, float, float, float, float, float]:
        ts = time.perf_counter() if now is None else now
        if self._last_ts is None:
            dt = 0.004
        else:
            dt = ts - self._last_ts
            if dt < 0.0001:
                dt = 0.0001
            elif dt > 0.1:
                dt = 0.1
        self._last_ts = ts

        sx, sy, sz = gx, -gz, gy
        ax_s, ay_s, az_s = ax, -az, ay

        q0 = self._qw
        q1 = self._qx
        q2 = self._qy
        q3 = self._qz

        q_dot1 = 0.5 * (-q1 * sx - q2 * sy - q3 * sz)
        q_dot2 = 0.5 * (q0 * sx + q2 * sz - q3 * sy)
        q_dot3 = 0.5 * (q0 * sy - q1 * sz + q3 * sx)
        q_dot4 = 0.5 * (q0 * sz + q1 * sy - q2 * sx)

        a_norm = math.sqrt(ax_s * ax_s + ay_s * ay_s + az_s * az_s)
        if a_norm > 1e-6:
            inv_a = 1.0 / a_norm
            ax_s *= inv_a
            ay_s *= inv_a
            az_s *= inv_a

            _2q0 = 2.0 * q0
            _2q1 = 2.0 * q1
            _2q2 = 2.0 * q2
            _2q3 = 2.0 * q3
            _4q0 = 4.0 * q0
            _4q1 = 4.0 * q1
            _4q2 = 4.0 * q2
            _8q1 = 8.0 * q1
            _8q2 = 8.0 * q2
            q0q0 = q0 * q0
            q1q1 = q1 * q1
            q2q2 = q2 * q2
            q3q3 = q3 * q3

            s0 = _4q0 * q2q2 + _2q2 * ax_s + _4q0 * q1q1 - _2q1 * ay_s
            s1 = (
                _4q1 * q3q3
                - _2q3 * ax_s
                + 4.0 * q0q0 * q1
                - _2q0 * ay_s
                - _4q1
                + _8q1 * q1q1
                + _8q1 * q2q2
                + _4q1 * az_s
            )
            s2 = (
                4.0 * q0q0 * q2
                + _2q0 * ax_s
                + _4q2 * q3q3
                - _2q3 * ay_s
                - _4q2
                + _8q2 * q1q1
                + _8q2 * q2q2
                + _4q2 * az_s
            )
            s3 = 4.0 * q1q1 * q3 - _2q1 * ax_s + 4.0 * q2q2 * q3 - _2q2 * ay_s

            s_norm = math.sqrt(s0 * s0 + s1 * s1 + s2 * s2 + s3 * s3)
            if s_norm > 1e-9:
                inv_s = self._beta / s_norm
                q_dot1 -= s0 * inv_s
                q_dot2 -= s1 * inv_s
                q_dot3 -= s2 * inv_s
                q_dot4 -= s3 * inv_s

        q0 += q_dot1 * dt
        q1 += q_dot2 * dt
        q2 += q_dot3 * dt
        q3 += q_dot4 * dt

        q_norm = math.sqrt(q0 * q0 + q1 * q1 + q2 * q2 + q3 * q3)
        if q_norm > 1e-9:
            inv_q = 1.0 / q_norm
            q0 *= inv_q
            q1 *= inv_q
            q2 *= inv_q
            q3 *= inv_q

        self._qw = q0
        self._qx = q1
        self._qy = q2
        self._qz = q3
        self._initialized = True

        pitch, roll, yaw = self._euler_deg(q0, q1, q2, q3)
        return (pitch, roll, yaw, q0, q1, q2, q3)

    def update(
        self,
        gx: float,
        gy: float,
        gz: float,
        ax: float,
        ay: float,
        az: float,
        now: float | None = None,
    ) -> Orientation:
        pitch, roll, yaw, q0, q1, q2, q3 = self._step(gx, gy, gz, ax, ay, az, now)
        return Orientation(
            pitch=pitch,
            roll=roll,
            yaw=yaw,
            qw=q0,
            qx=q1,
            qy=q2,
            qz=q3,
        )

    def update_dict(
        self,
        gx: float,
        gy: float,
        gz: float,
        ax: float,
        ay: float,
        az: float,
        now: float | None = None,
    ) -> dict[str, Any]:
        pitch, roll, yaw, q0, q1, q2, q3 = self._step(gx, gy, gz, ax, ay, az, now)
        return {
            "pitch": pitch,
            "roll": roll,
            "yaw": yaw,
            "qw": q0,
            "qx": q1,
            "qy": q2,
            "qz": q3,
        }

    @property
    def current(self) -> Orientation | None:
        if not self._initialized:
            return None
        pitch, roll, yaw = self._euler_deg(self._qw, self._qx, self._qy, self._qz)
        return Orientation(
            pitch=pitch,
            roll=roll,
            yaw=yaw,
            qw=self._qw,
            qx=self._qx,
            qy=self._qy,
            qz=self._qz,
        )
