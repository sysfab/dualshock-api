import glob
import os
import sys


def _find_native_sdl2_dir() -> str | None:
    if not sys.platform.startswith("linux"):
        return None

    candidates: list[str] = [
        "/run/current-system/sw/lib",
        f"/etc/profiles/per-user/{os.getenv('USER', '')}/lib",
        "/usr/lib",
        "/usr/lib64",
        "/usr/lib/x86_64-linux-gnu",
        "/usr/lib/aarch64-linux-gnu",
    ]
    for directory in candidates:
        if os.path.isfile(os.path.join(directory, "libSDL2-2.0.so.0")):
            return directory

    for pattern in (
        "/nix/store/*-sdl2-compat-*/lib/libSDL2-2.0.so.0",
        "/nix/store/*-SDL2-2.*/lib/libSDL2-2.0.so.0",
    ):
        matches = sorted(glob.glob(pattern))
        if matches:
            return os.path.dirname(matches[-1])

    return None


def configure_sdl_dll_path() -> None:
    if os.environ.get("PYSDL2_DLL_PATH"):
        return
    native_dir = _find_native_sdl2_dir()
    if native_dir:
        os.environ["PYSDL2_DLL_PATH"] = native_dir


configure_sdl_dll_path()
