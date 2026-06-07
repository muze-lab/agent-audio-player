# Agent Audio Player

`agent-audio-player` is a small headless audio player designed for agent control.

It uses `mpv` as the playback backend and exposes a compact CLI surface that works well with LLM-style semantic control.

## Features

- Headless playback with no GUI dependency
- Agent-friendly commands and JSON output
- Cross-platform transport:
  - Windows named pipes
  - macOS/Linux Unix sockets
- Precise seeking and optional audible seek cues
- Adjustable playback speed at start time and during playback

## Requirements

- Python 3.11+
- `mpv` available on the machine

## Install

From this project directory:

```bash
pip install -e .
```

Then use:

```bash
agent-audio-player --help
```

On Windows, `pip install --user` may place the executable under a user scripts directory such as:

```text
C:\Users\<you>\AppData\Roaming\Python\Python314\Scripts
```

If `agent-audio-player` is not found, add that directory to `PATH` or invoke the compatibility shim in this repo.

## Core Commands

```bash
agent-audio-player play <file-or-url>
agent-audio-player play <file-or-url> --speed 1.25
agent-audio-player pause
agent-audio-player resume
agent-audio-player stop
agent-audio-player quit
agent-audio-player status --json
agent-audio-player position --json
agent-audio-player speed 1.5 --json
```

## Movement

All movement commands default to a short audible cue:

```bash
agent-audio-player seek 45 --json
agent-audio-player seek -12 --json
agent-audio-player seek-to 600 --json
agent-audio-player forward 30 --json
agent-audio-player back 15 --json
```

Use `--no-cue` for silent jumps:

```bash
agent-audio-player seek-to 160 --no-cue --json
```

Explicit cue-first aliases are also available:

```bash
agent-audio-player scrub-forward 30 --json
agent-audio-player scrub-back 30 --json
```

## Notes

- On Windows, the default IPC endpoint is `\\.\pipe\agent-audio-player`.
- On macOS and Linux, the default IPC endpoint is `/tmp/agent-audio-player.sock`.
- Set `AGENT_AUDIO_PLAYER_MPV_BIN` if `mpv` is installed in a non-standard location.
- Set `AGENT_AUDIO_PLAYER_SERVER` to isolate multiple background players.
