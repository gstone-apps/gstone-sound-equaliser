"""Turn the filter-chain on and off, and follow the active output.

Switching on writes one drop-in under ~/.config/pipewire/filter-chain.conf.d/
and starts the user filter-chain service. After that, headphone changes move
the playback stream with pactl. Slider changes update filter controls in place
and do not restart the service. Quit, Ctrl+C and logout send sound to the
output being followed. Closing the panel leaves the chain running.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from gstone_light_eq import APP_NAME
from gstone_light_eq.chain import SINK_NAME, compressor_control, live_controls, render_conf
from gstone_light_eq.host import host_env
from gstone_light_eq.plugins import find_missing_packs, packs_message, with_pack_hint
from gstone_light_eq.follow import (
    EASY_EFFECTS_SINK,
    SKIP_SINKS,
    SinkInfo,
    StreamInfo,
    decide,
    fallback_sink,
    hardware_behind_easyeffects,
    is_our_stream,
    label_for,
    parse_short_sinks,
    parse_sink_inputs,
    resolve_choice,
    should_pull,
    skip_repeated_easyeffects_grab,
)
from gstone_light_eq.preset import COMP_THRESHOLD_DB, Preset, user_data_dir


CONF_DIR = Path.home() / ".config" / "pipewire" / "filter-chain.conf.d"
CONF_FILE = CONF_DIR / "99-gstone-light-eq.conf"
STATE_FILE = user_data_dir() / "state.json"
# The chain that is already running was started at the normal threshold.
_threshold_sent = COMP_THRESHOLD_DB
# How many times this process has moved the route while Easy Effects held the default.
_easyeffects_grabs = 0

PACTL_MISSING = (
    f"{APP_NAME} needs the pactl sound tool, which is not installed on this computer.\n\n"
    "Ubuntu / Linux Mint / Debian: sudo apt install pulseaudio-utils\n"
    "Fedora: sudo dnf install pulseaudio-utils\n"
    "Arch / Manjaro / CachyOS: sudo pacman -S libpulse"
)


class EngineError(RuntimeError):
    pass


def pactl_available() -> bool:
    """True when the host has the pactl command."""
    return shutil.which("pactl") is not None


@dataclass
class RouteState:
    active: bool = False
    previous_sink: str = ""
    saved_sink: str = ""
    note: str = ""

    def restore_command(self) -> str:
        if self.previous_sink:
            return f"pactl set-default-sink {self.previous_sink}"
        return "pactl set-default-sink @DEFAULT_SINK@"


@dataclass
class Snapshot:
    default_sink: str
    sinks: list[SinkInfo]
    inputs: list[StreamInfo]
    easyeffects_hardware: str | None


def _run(command: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
    print(f"{APP_NAME}:", " ".join(command), flush=True)
    try:
        return subprocess.run(
            command,
            check=check,
            text=True,
            capture_output=True,
            env=host_env(),
        )
    except FileNotFoundError as exc:
        if command and command[0] == "pactl":
            if check:
                raise EngineError(PACTL_MISSING) from exc
            return subprocess.CompletedProcess(command, 127, "", str(exc))
        raise


def default_sink() -> str:
    result = _run(["pactl", "get-default-sink"])
    return result.stdout.strip()


def _set_default_sink(name: str) -> None:
    _run(["pactl", "set-default-sink", name])


def _sink_exists(name: str) -> bool:
    result = _run(["pactl", "list", "short", "sinks"], check=False)
    return any(line.split("\t")[1] == name for line in result.stdout.splitlines() if "\t" in line)


def load_state() -> RouteState:
    if not STATE_FILE.is_file():
        return RouteState()
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return RouteState()
    previous = str(data.get("previous_sink") or "")
    saved = str(data.get("saved_sink") or previous)
    return RouteState(active=bool(data.get("active")), previous_sink=previous, saved_sink=saved)


def save_state(state: RouteState) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(
        json.dumps(
            {
                "active": state.active,
                "previous_sink": state.previous_sink,
                "saved_sink": state.saved_sink,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def _wait_for_sink(timeout: float = 4.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _sink_exists(SINK_NAME):
            return True
        time.sleep(0.2)
    return False


def _other_dropins() -> bool:
    if not CONF_DIR.is_dir():
        return False
    return any(path != CONF_FILE and path.suffix == ".conf" for path in CONF_DIR.iterdir())


def _stop_service() -> None:
    if _other_dropins():
        _run(["systemctl", "--user", "restart", "filter-chain.service"], check=False)
    else:
        _run(["systemctl", "--user", "stop", "filter-chain.service"], check=False)


def _inputs() -> list[StreamInfo]:
    short = _run(["pactl", "list", "short", "sinks"], check=False)
    long = _run(["pactl", "list", "sink-inputs"], check=False)
    return parse_sink_inputs(long.stdout, parse_short_sinks(short.stdout))


def _move_apps_from_us(to_sink: str) -> None:
    if not to_sink or to_sink in SKIP_SINKS:
        return
    for stream in _inputs():
        if is_our_stream(stream) or stream.sink != SINK_NAME or not stream.index:
            continue
        _run(["pactl", "move-sink-input", stream.index, to_sink], check=False)


def snapshot() -> Snapshot:
    dumped = _run(["pw-dump", "Node"])
    nodes = json.loads(dumped.stdout)
    sinks: list[SinkInfo] = []
    for node in nodes:
        info = node.get("info") or {}
        props = info.get("props") or {}
        if props.get("media.class") != "Audio/Sink":
            continue
        name = str(props.get("node.name") or "")
        if not name:
            continue
        description = str(props.get("node.description") or props.get("media.name") or "")
        sinks.append(SinkInfo(name=name, description=description, running=info.get("state") == "running"))
    links = _run(["pw-link", "-l"], check=False)
    names = {sink.name for sink in sinks}
    return Snapshot(
        default_sink=default_sink(),
        sinks=sinks,
        inputs=_inputs(),
        easyeffects_hardware=hardware_behind_easyeffects(links.stdout, names),
    )


def _initial_target(snap: Snapshot, state: RouteState) -> str:
    chosen = resolve_choice(snap.default_sink, snap.easyeffects_hardware)
    if chosen:
        return chosen
    names = {sink.name for sink in snap.sinks}
    if state.previous_sink in names and state.previous_sink not in SKIP_SINKS:
        return state.previous_sink
    return fallback_sink(snap.sinks, state.saved_sink or state.previous_sink)


def _give_back(previous: str) -> None:
    """Remove the chain and return the default sink if Light EQ took it."""
    try:
        current = default_sink()
    except (subprocess.CalledProcessError, EngineError, OSError):
        current = ""
    if current == SINK_NAME and previous and previous not in SKIP_SINKS:
        try:
            _set_default_sink(previous)
            _move_apps_from_us(previous)
        except (subprocess.CalledProcessError, EngineError, OSError):
            pass
    CONF_FILE.unlink(missing_ok=True)
    _stop_service()
    state = load_state()
    state.active = False
    if previous:
        state.previous_sink = previous
    save_state(state)


def sync_conf(preset: Preset, target: str) -> None:
    """Rewrite the drop-in so the next start matches. Does not restart PipeWire."""
    CONF_DIR.mkdir(parents=True, exist_ok=True)
    CONF_FILE.write_text(render_conf(preset, target or None), encoding="utf-8")


def _rate_from_node(info: dict) -> int:
    params = info.get("params") or {}
    formats = params.get("Format") or params.get("EnumFormat") or []
    if isinstance(formats, dict):
        formats = [formats]
    if isinstance(formats, list):
        for item in formats:
            if isinstance(item, dict) and isinstance(item.get("rate"), int):
                return int(item["rate"])
    return 48000


def _filter_node() -> tuple[int, int]:
    dumped = _run(["pw-dump", "Node"])
    nodes = json.loads(dumped.stdout)
    for node in nodes:
        info = node.get("info") or {}
        props = info.get("props") or {}
        if props.get("node.name") == SINK_NAME:
            return int(node["id"]), _rate_from_node(info)
    raise EngineError(f"{APP_NAME} is not running, so the sliders were not applied.")


def _params_text(pairs: list[tuple[str, float]]) -> str:
    bits: list[str] = []
    for name, value in pairs:
        text = f"{value:.8f}".rstrip("0").rstrip(".")
        if text in ("", "-0"):
            text = "0"
        bits.append(json.dumps(name))
        bits.append(text)
    return "{ params = [ " + " ".join(bits) + " ] }"


def apply_sliders(preset: Preset) -> None:
    """Update the running filters. Leaves the chain running if the update fails."""
    global _threshold_sent
    state = load_state()
    if not state.active:
        return
    sync_conf(preset, state.previous_sink)
    node_id, rate = _filter_node()
    result = _run(
        ["pw-cli", "set-param", str(node_id), "Props", _params_text(live_controls(preset, rate))],
        check=False,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise EngineError(detail or "Could not update the filters. The chain was left running.")
    if preset.comp_threshold_db == _threshold_sent:
        return
    # One try per value. The curve above has already been applied. The chain
    # file carries this threshold the next time Light EQ is switched on.
    _run(
        ["pw-cli", "set-param", str(node_id), "Props", _params_text([compressor_control(preset)])],
        check=False,
    )
    _threshold_sent = preset.comp_threshold_db


def retarget(target: str) -> None:
    """Move Light EQ's output onto a real device and pull streams back onto Light EQ."""
    if not target or target in SKIP_SINKS:
        raise EngineError(f"{APP_NAME} will not send sound into itself or into Easy Effects.")
    _set_default_sink(SINK_NAME)
    for stream in _inputs():
        if is_our_stream(stream) and stream.sink != target and stream.index:
            _run(["pactl", "move-sink-input", stream.index, target], check=False)
    for stream in _inputs():
        if stream.sink == target and should_pull(stream):
            _run(["pactl", "move-sink-input", stream.index, SINK_NAME], check=False)
    state = load_state()
    state.active = True
    state.previous_sink = target
    if not state.saved_sink:
        state.saved_sink = target
    save_state(state)


def follow_once() -> RouteState:
    """React to one route change. Does nothing while Light EQ is off."""
    global _easyeffects_grabs
    state = load_state()
    if not state.active:
        return state
    try:
        snap = snapshot()
    except (subprocess.CalledProcessError, json.JSONDecodeError, EngineError, OSError) as exc:
        if isinstance(exc, EngineError):
            raise
        raise EngineError("Could not read the current sound route.") from exc
    output_sink = ""
    for stream in snap.inputs:
        if is_our_stream(stream):
            output_sink = stream.sink
            break
    plan = decide(
        snap.default_sink,
        snap.sinks,
        output_sink,
        state.previous_sink,
        state.saved_sink,
        snap.easyeffects_hardware,
    )
    if plan.action == "lost":
        state.note = "On. No other output is available. Sound stays on the default output."
        return state
    if plan.action in ("follow", "repair", "fallback") and plan.target:
        if skip_repeated_easyeffects_grab(snap.default_sink, _easyeffects_grabs):
            label = label_for(snap.sinks, state.previous_sink)
            state.note = f"On. Following {label}." if label else f"On. Sound goes through {APP_NAME}."
            return state
        retarget(plan.target)
        if snap.default_sink == EASY_EFFECTS_SINK:
            _easyeffects_grabs += 1
        else:
            _easyeffects_grabs = 0
        state = load_state()
        label = label_for(snap.sinks, plan.target)
        if plan.action == "fallback":
            state.note = f"On. The followed output went away. Now following {label}."
        else:
            state.note = f"On. Following {label}."
        return state
    label = label_for(snap.sinks, state.previous_sink)
    state.note = f"On. Following {label}." if label else f"On. Sound goes through {APP_NAME}."
    return state


def switch_on(preset: Preset) -> RouteState:
    """Point sound at Light EQ. Restores the old sink if the new one does not appear.

    Missing sound packs abort here, before the route is changed.
    Missing pactl also aborts here, so the panel can stay open and explain how to install it.
    """
    if not pactl_available():
        raise EngineError(PACTL_MISSING)
    missing = find_missing_packs()
    if missing:
        raise EngineError(packs_message(missing))
    try:
        snap = snapshot()
    except (subprocess.CalledProcessError, json.JSONDecodeError, EngineError, OSError) as exc:
        if isinstance(exc, EngineError):
            raise
        raise EngineError(with_pack_hint("Could not read the current sound route.")) from exc
    state = load_state()
    target = _initial_target(snap, state)
    if not target or target in SKIP_SINKS:
        raise EngineError(
            with_pack_hint(
                "No output to return to. Switch sound back from the audio panel, then try again."
            )
        )

    try:
        sync_conf(preset, target)
        _run(["systemctl", "--user", "restart", "filter-chain.service"])
        if not _wait_for_sink():
            raise EngineError(
                f"The {APP_NAME} sink did not appear. Sound was sent back to the previous output."
            )
        retarget(target)
    except (subprocess.CalledProcessError, EngineError, OSError) as exc:
        _give_back(target)
        if isinstance(exc, EngineError) and str(exc) == PACTL_MISSING:
            raise
        message = exc.stderr.strip() if isinstance(exc, subprocess.CalledProcessError) and exc.stderr else str(exc)
        raise EngineError(with_pack_hint(message or f"Could not start {APP_NAME}.")) from exc

    global _threshold_sent
    _threshold_sent = preset.comp_threshold_db
    state = load_state()
    state.saved_sink = target
    state.note = f"On. Following {label_for(snap.sinks, target)}."
    save_state(state)
    return state


def switch_off() -> RouteState:
    """Send sound to the output Light EQ is following now."""
    state = load_state()
    try:
        current = default_sink()
    except (subprocess.CalledProcessError, EngineError, OSError):
        current = ""
    if not state.active and not CONF_FILE.exists() and current != SINK_NAME:
        return state

    target = state.previous_sink
    try:
        snap = snapshot()
    except (subprocess.CalledProcessError, json.JSONDecodeError, EngineError, OSError):
        snap = None
    if snap is not None:
        names = {sink.name for sink in snap.sinks}
        if target not in names or target in SKIP_SINKS:
            target = fallback_sink(snap.sinks, state.saved_sink or state.previous_sink)
    if target and target not in SKIP_SINKS:
        try:
            _set_default_sink(target)
            _move_apps_from_us(target)
        except (subprocess.CalledProcessError, EngineError, OSError):
            pass
    CONF_FILE.unlink(missing_ok=True)
    _stop_service()
    state.active = False
    if target and target not in SKIP_SINKS:
        state.previous_sink = target
    state.note = ""
    save_state(state)
    return state


def recover_if_stuck() -> RouteState:
    """If a previous run died after taking the default sink, give it back.

    An active chain that is still present is left running. Quit, Ctrl+C and
    logout switch it off. Closing the panel does not.
    """
    state = load_state()
    if not pactl_available():
        return state
    try:
        up = _sink_exists(SINK_NAME)
        current = default_sink()
    except (subprocess.CalledProcessError, EngineError, OSError):
        return state
    if state.active and up:
        return state
    if state.active and not up:
        state.active = False
        save_state(state)
        return state
    if current == SINK_NAME and state.previous_sink and state.previous_sink not in SKIP_SINKS:
        try:
            _set_default_sink(state.previous_sink)
            _move_apps_from_us(state.previous_sink)
        except (subprocess.CalledProcessError, EngineError, OSError):
            pass
    return state
