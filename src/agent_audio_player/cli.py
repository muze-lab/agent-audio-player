from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from .backend import (
    DEFAULT_PLAYBACK_SPEED,
    DEFAULT_SCRUB_CUE_SECONDS,
    DEFAULT_SCRUB_SPEED,
    DEFAULT_SERVER,
    MpvBackend,
    PlayerError,
)


def add_common(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    subparser.add_argument(
        "--server",
        default=os.getenv("AGENT_AUDIO_PLAYER_SERVER", os.getenv("XYZ_PLAYER_SERVER", DEFAULT_SERVER)),
        help="mpv IPC server name; defaults to %(default)s",
    )


def add_move_options(subparser: argparse.ArgumentParser) -> None:
    add_common(subparser)
    subparser.add_argument("--no-cue", action="store_true", help="jump silently without the audible high-speed cue")
    subparser.add_argument(
        "--scrub-speed",
        type=float,
        default=DEFAULT_SCRUB_SPEED,
        help="temporary playback speed used for the audible cue; defaults to %(default)s",
    )
    subparser.add_argument(
        "--cue-seconds",
        type=float,
        default=DEFAULT_SCRUB_CUE_SECONDS,
        help="duration of the audible cue in seconds; defaults to %(default)s",
    )


def backend_from_args(args: argparse.Namespace) -> MpvBackend:
    return MpvBackend(server=args.server)


def command_play(args: argparse.Namespace) -> dict[str, Any]:
    return backend_from_args(args).play(args.source, speed=args.speed)


def command_pause(args: argparse.Namespace) -> dict[str, Any]:
    return backend_from_args(args).pause()


def command_resume(args: argparse.Namespace) -> dict[str, Any]:
    return backend_from_args(args).resume()


def command_stop(args: argparse.Namespace) -> dict[str, Any]:
    return backend_from_args(args).stop()


def command_quit(args: argparse.Namespace) -> dict[str, Any]:
    return backend_from_args(args).quit()


def command_status(args: argparse.Namespace) -> dict[str, Any]:
    result = backend_from_args(args).status()
    result["action"] = "status"
    return result


def command_position(args: argparse.Namespace) -> dict[str, Any]:
    result = backend_from_args(args).status()
    return {
        "action": "position",
        "running": result.get("running", False),
        "server": result.get("server", args.server),
        "path": result.get("path"),
        "paused": result.get("paused"),
        "idle": result.get("idle"),
        "time_pos": result.get("time_pos"),
        "duration": result.get("duration"),
        "speed": result.get("speed"),
    }


def command_speed(args: argparse.Namespace) -> dict[str, Any]:
    return backend_from_args(args).set_speed_value(args.value)


def command_seek(args: argparse.Namespace) -> dict[str, Any]:
    backend = backend_from_args(args)
    current = float(backend.status().get("time_pos") or 0.0)
    return backend.move_to(
        current + args.seconds,
        action="seek",
        no_cue=args.no_cue,
        cue_seconds=args.cue_seconds,
        scrub_speed=args.scrub_speed,
        delta_seconds=args.seconds,
    )


def command_seek_to(args: argparse.Namespace) -> dict[str, Any]:
    return backend_from_args(args).move_to(
        args.seconds,
        action="seek-to",
        no_cue=args.no_cue,
        cue_seconds=args.cue_seconds,
        scrub_speed=args.scrub_speed,
    )


def command_forward(args: argparse.Namespace) -> dict[str, Any]:
    backend = backend_from_args(args)
    seconds = abs(args.seconds)
    current = float(backend.status().get("time_pos") or 0.0)
    return backend.move_to(
        current + seconds,
        action="forward",
        no_cue=args.no_cue,
        cue_seconds=args.cue_seconds,
        scrub_speed=args.scrub_speed,
        delta_seconds=seconds,
    )


def command_back(args: argparse.Namespace) -> dict[str, Any]:
    backend = backend_from_args(args)
    seconds = abs(args.seconds)
    current = float(backend.status().get("time_pos") or 0.0)
    return backend.move_to(
        current - seconds,
        action="back",
        no_cue=args.no_cue,
        cue_seconds=args.cue_seconds,
        scrub_speed=args.scrub_speed,
        delta_seconds=-seconds,
    )


def command_scrub_forward(args: argparse.Namespace) -> dict[str, Any]:
    args.no_cue = False
    return command_forward(args)


def command_scrub_back(args: argparse.Namespace) -> dict[str, Any]:
    args.no_cue = False
    return command_back(args)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Agent-facing headless audio player backed by mpv.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    play = subparsers.add_parser("play", help="play a file or URL, replacing the current track")
    add_common(play)
    play.add_argument("source", help="audio file path or URL")
    play.add_argument("--speed", type=float, default=DEFAULT_PLAYBACK_SPEED, help="initial playback speed; defaults to %(default)s")
    play.set_defaults(func=command_play)

    pause = subparsers.add_parser("pause", help="pause playback")
    add_common(pause)
    pause.set_defaults(func=command_pause)

    resume = subparsers.add_parser("resume", help="resume playback")
    add_common(resume)
    resume.set_defaults(func=command_resume)

    stop = subparsers.add_parser("stop", help="stop the current track but keep the player alive")
    add_common(stop)
    stop.set_defaults(func=command_stop)

    quit_cmd = subparsers.add_parser("quit", help="quit the background mpv process")
    add_common(quit_cmd)
    quit_cmd.set_defaults(func=command_quit)

    status = subparsers.add_parser("status", help="report player status")
    add_common(status)
    status.set_defaults(func=command_status)

    position = subparsers.add_parser("position", help="report current playback position")
    add_common(position)
    position.set_defaults(func=command_position)

    speed = subparsers.add_parser("speed", help="set playback speed")
    add_common(speed)
    speed.add_argument("value", type=float, help="target playback speed, for example 1.25")
    speed.set_defaults(func=command_speed)

    seek = subparsers.add_parser("seek", help="seek relative seconds")
    add_move_options(seek)
    seek.add_argument("seconds", type=float, help="seconds to seek; negative values rewind")
    seek.set_defaults(func=command_seek)

    seek_to = subparsers.add_parser("seek-to", help="seek to an absolute position in seconds")
    add_move_options(seek_to)
    seek_to.add_argument("seconds", type=float, help="absolute playback position in seconds")
    seek_to.set_defaults(func=command_seek_to)

    forward = subparsers.add_parser("forward", help="seek forward by N seconds")
    add_move_options(forward)
    forward.add_argument("seconds", type=float, help="seconds to skip forward")
    forward.set_defaults(func=command_forward)

    back = subparsers.add_parser("back", help="seek backward by N seconds")
    add_move_options(back)
    back.add_argument("seconds", type=float, help="seconds to skip backward")
    back.set_defaults(func=command_back)

    scrub_forward = subparsers.add_parser("scrub-forward", help="explicit cue-based forward seek")
    add_move_options(scrub_forward)
    scrub_forward.add_argument("seconds", type=float, help="seconds to skip forward")
    scrub_forward.set_defaults(func=command_scrub_forward)

    scrub_back = subparsers.add_parser("scrub-back", help="explicit cue-based backward seek")
    add_move_options(scrub_back)
    scrub_back.add_argument("seconds", type=float, help="seconds to skip backward")
    scrub_back.set_defaults(func=command_scrub_back)

    return parser


def render_result(result: dict[str, Any], as_json: bool) -> None:
    if as_json:
        json.dump(result, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
        return

    if not result.get("running"):
        print("agent-audio-player is not running")
        return

    parts = [f"action={result.get('action')}", f"paused={result.get('paused')}", f"idle={result.get('idle')}"]
    if result.get("speed") is not None:
        parts.append(f"speed={result.get('speed')}")
    if result.get("path"):
        parts.append(f"path={result['path']}")
    print(" ".join(parts))


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result = args.func(args)
    except PlayerError as exc:
        if getattr(args, "json", False):
            json.dump({"error": str(exc)}, sys.stdout, ensure_ascii=False, indent=2)
            sys.stdout.write("\n")
        else:
            print(f"error: {exc}", file=sys.stderr)
        return 1

    render_result(result, getattr(args, "json", False))
    return 0
