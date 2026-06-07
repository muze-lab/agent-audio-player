from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

DEFAULT_SERVER = "agent-audio-player"
DEFAULT_PLAYBACK_SPEED = 1.0
DEFAULT_SCRUB_SPEED = 10.0
DEFAULT_SCRUB_CUE_SECONDS = 0.75
STARTUP_TIMEOUT_SECONDS = 8.0
REQUEST_TIMEOUT_SECONDS = 5.0


class PlayerError(RuntimeError):
    """Raised when the player cannot satisfy a control request."""


class IpcConnection:
    """Minimal line-oriented transport for mpv JSON IPC."""

    def __init__(self, reader: Any, writer: Any) -> None:
        self._reader = reader
        self._writer = writer

    def write_json(self, payload: dict[str, Any]) -> None:
        message = json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n"
        self._writer.write(message)
        self._writer.flush()

    def read_line(self) -> bytes:
        buffer = bytearray()
        while True:
            chunk = self._reader.read(1)
            if not chunk:
                raise PlayerError("mpv IPC closed unexpectedly")
            if chunk == b"\n":
                return bytes(buffer)
            buffer.extend(chunk)

    def close(self) -> None:
        for target in (self._reader, self._writer):
            try:
                target.close()
            except Exception:
                pass


def server_endpoint(server: str) -> str:
    if os.name == "nt":
        return rf"\\.\pipe\{server}"
    return f"/tmp/{server}.sock"


def detect_mpv_binary() -> str:
    candidates: list[str] = []
    env_value = os.getenv("AGENT_AUDIO_PLAYER_MPV_BIN") or os.getenv("XYZ_MPV_BIN")
    if env_value:
        candidates.append(env_value)

    resolved = shutil.which("mpv")
    if resolved:
        candidates.append(resolved)

    if os.name == "nt":
        local = Path.home() / "AppData" / "Local"
        candidates.extend(
            [
                str(local / "Microsoft" / "WinGet" / "Links" / "mpv.exe"),
                str(local / "Programs" / "mpv" / "mpv.exe"),
            ]
        )
        package_root = local / "Microsoft" / "WinGet" / "Packages"
        if package_root.exists():
            for match in sorted(package_root.glob("mpv-player.mpv-CI.MSVC_*")):
                candidates.append(str(match / "mpv.exe"))

    seen: set[str] = set()
    for candidate in candidates:
        if not candidate or candidate in seen:
            continue
        seen.add(candidate)
        if Path(candidate).exists():
            return candidate

    raise PlayerError(
        "mpv binary not found; install mpv or set AGENT_AUDIO_PLAYER_MPV_BIN to the full mpv executable path"
    )


def normalize_media_source(value: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme in {"http", "https", "file"}:
        return value

    path = Path(value).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    path = path.resolve()
    if not path.exists():
        raise PlayerError(f"audio file does not exist: {path}")
    return str(path)


def clamp_position(value: float, duration: float | None) -> float:
    if duration is None:
        return max(0.0, value)
    return min(max(0.0, value), max(0.0, duration - 0.05))


class MpvBackend:
    def __init__(self, server: str = DEFAULT_SERVER) -> None:
        self.server = server

    def connect(self, timeout: float = REQUEST_TIMEOUT_SECONDS) -> IpcConnection:
        endpoint = server_endpoint(self.server)
        deadline = time.time() + timeout
        last_error: Exception | None = None

        while time.time() < deadline:
            try:
                if os.name == "nt":
                    flags = os.O_RDWR | getattr(os, "O_BINARY", 0)
                    fd = os.open(endpoint, flags)
                    stream = os.fdopen(fd, "r+b", buffering=0)
                    return IpcConnection(stream, stream)

                client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                client.connect(endpoint)
                stream = client.makefile("rwb", buffering=0)
                return IpcConnection(stream, stream)
            except (FileNotFoundError, ConnectionRefusedError, OSError) as exc:
                last_error = exc
                time.sleep(0.1)

        message = f"could not connect to mpv IPC server '{self.server}'"
        if last_error:
            message = f"{message}: {last_error}"
        raise PlayerError(message)

    def send_command(self, connection: IpcConnection, command: list[Any], request_id: int) -> dict[str, Any]:
        connection.write_json({"command": command, "request_id": request_id})
        while True:
            payload = json.loads(connection.read_line().decode("utf-8"))
            if payload.get("request_id") != request_id:
                continue
            if payload.get("error") not in (None, "success"):
                raise PlayerError(f"mpv command failed: {payload.get('error')}")
            return payload

    def get_property(self, connection: IpcConnection, name: str, request_id: int) -> Any:
        try:
            return self.send_command(connection, ["get_property", name], request_id).get("data")
        except PlayerError as exc:
            if "property unavailable" in str(exc):
                return None
            raise

    def set_property(self, connection: IpcConnection, name: str, value: Any, request_id: int) -> None:
        self.send_command(connection, ["set_property", name, value], request_id)

    def start(self, media: str | None = None) -> int:
        mpv_bin = detect_mpv_binary()
        args = [
            mpv_bin,
            "--no-config",
            "--no-video",
            "--force-window=no",
            "--idle=yes",
            "--keep-open=yes",
            "--terminal=no",
            "--really-quiet",
            "--audio-display=no",
            f"--input-ipc-server={server_endpoint(self.server)}",
        ]
        if media is not None:
            args.append(media)

        kwargs: dict[str, Any] = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "start_new_session": True,
        }
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

        process = subprocess.Popen(args, **kwargs)
        self.connect(timeout=STARTUP_TIMEOUT_SECONDS).close()
        return process.pid

    def ensure_started(self) -> tuple[bool, int | None]:
        try:
            conn = self.connect(timeout=0.2)
        except PlayerError:
            return True, self.start()
        conn.close()
        return False, None

    def status(self) -> dict[str, Any]:
        try:
            conn = self.connect(timeout=0.2)
        except PlayerError:
            return {"running": False, "server": self.server}

        try:
            return {
                "running": True,
                "server": self.server,
                "paused": self.get_property(conn, "pause", 1),
                "idle": self.get_property(conn, "core-idle", 2),
                "path": self.get_property(conn, "path", 3),
                "time_pos": self.get_property(conn, "time-pos", 4),
                "duration": self.get_property(conn, "duration", 5),
                "speed": self.get_property(conn, "speed", 6),
            }
        finally:
            conn.close()

    def play(self, source: str, speed: float = DEFAULT_PLAYBACK_SPEED) -> dict[str, Any]:
        normalized = normalize_media_source(source)
        started, pid = self.ensure_started()
        conn = self.connect()
        try:
            self.send_command(conn, ["loadfile", normalized, "replace"], 11)
            self.set_property(conn, "speed", float(speed), 12)
            self.set_property(conn, "pause", False, 13)
        finally:
            conn.close()
        result = self.status()
        result.update({"action": "play", "started_process": started, "pid": pid})
        return result

    def pause(self) -> dict[str, Any]:
        conn = self.connect()
        try:
            self.set_property(conn, "pause", True, 21)
        finally:
            conn.close()
        result = self.status()
        result["action"] = "pause"
        return result

    def resume(self) -> dict[str, Any]:
        conn = self.connect()
        try:
            self.set_property(conn, "pause", False, 31)
        finally:
            conn.close()
        result = self.status()
        result["action"] = "resume"
        return result

    def stop(self) -> dict[str, Any]:
        conn = self.connect()
        try:
            try:
                self.send_command(conn, ["stop"], 41)
            except PlayerError as exc:
                if "closed unexpectedly" not in str(exc):
                    raise
        finally:
            conn.close()
        time.sleep(0.1)
        result = self.status()
        result["action"] = "stop"
        return result

    def quit(self) -> dict[str, Any]:
        conn = self.connect()
        try:
            try:
                self.send_command(conn, ["quit"], 61)
            except PlayerError as exc:
                if "closed unexpectedly" not in str(exc):
                    raise
        finally:
            conn.close()
        return {"action": "quit", "running": False, "server": self.server}

    def set_speed_value(self, value: float) -> dict[str, Any]:
        conn = self.connect()
        try:
            self.set_property(conn, "speed", float(value), 71)
        finally:
            conn.close()
        result = self.status()
        result["action"] = "speed"
        result["speed"] = float(value)
        return result

    def move_to(
        self,
        target: float,
        *,
        action: str,
        no_cue: bool = False,
        cue_seconds: float = DEFAULT_SCRUB_CUE_SECONDS,
        scrub_speed: float = DEFAULT_SCRUB_SPEED,
        delta_seconds: float | None = None,
    ) -> dict[str, Any]:
        use_cue = not no_cue
        conn = self.connect()
        try:
            duration = self.get_property(conn, "duration", 82)
            was_paused = bool(self.get_property(conn, "pause", 83))
            prior_pitch_correction = self.get_property(conn, "audio-pitch-correction", 84)
            clamped = clamp_position(target, duration)

            if use_cue:
                self.set_property(conn, "audio-pitch-correction", False, 85)
                self.set_property(conn, "speed", float(scrub_speed), 86)
                self.set_property(conn, "pause", False, 87)
                time.sleep(float(cue_seconds))

            self.set_property(conn, "time-pos", clamped, 88)

            if use_cue:
                self.set_property(conn, "speed", 1.0, 93)
                if prior_pitch_correction is not None:
                    self.set_property(conn, "audio-pitch-correction", prior_pitch_correction, 94)
                else:
                    self.set_property(conn, "audio-pitch-correction", True, 95)

            self.set_property(conn, "pause", was_paused, 96)
        finally:
            conn.close()

        result = self.status()
        result["action"] = action
        result["target_seconds"] = clamped
        result["cue"] = use_cue
        if delta_seconds is not None:
            result["delta_seconds"] = delta_seconds
        if use_cue:
            result["cue_seconds"] = cue_seconds
            result["scrub_speed"] = scrub_speed
        return result
