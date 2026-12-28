"""Decide which real output Light EQ should follow.

These functions do not talk to PipeWire. The panel calls them when a sink
event arrives, then the engine moves the playback stream.
"""

from __future__ import annotations

from dataclasses import dataclass

from gstone_light_eq.chain import (
    LEGACY_MEDIA_NAME,
    MEDIA_NAME,
    OUTPUT_NAME,
    PREVIOUS_MEDIA_NAME,
    SINK_NAME,
)

EASY_EFFECTS_SINK = "easyeffects_sink"
SKIP_SINKS = frozenset({SINK_NAME, EASY_EFFECTS_SINK})


@dataclass(frozen=True)
class SinkInfo:
    name: str
    description: str = ""
    running: bool = False


@dataclass(frozen=True)
class StreamInfo:
    index: str
    sink: str
    node_name: str = ""
    media_name: str = ""


@dataclass(frozen=True)
class Plan:
    action: str
    target: str = ""


def is_our_stream(stream: StreamInfo) -> bool:
    return stream.node_name == OUTPUT_NAME or stream.media_name in (
        MEDIA_NAME,
        LEGACY_MEDIA_NAME,
        PREVIOUS_MEDIA_NAME,
    )


def should_pull(stream: StreamInfo) -> bool:
    """True when a stream on the followed device should move onto Light EQ.

    Easy Effects streams stay where they are so the two chains are not stacked
    and sound is not sent back into Easy Effects.
    """
    if is_our_stream(stream) or not stream.index:
        return False
    name = stream.node_name.lower()
    media = stream.media_name.lower()
    if name.startswith("ee_") or "easyeffects" in name or "easy effects" in media:
        return False
    return True


def real_sinks(sinks: list[SinkInfo]) -> list[SinkInfo]:
    return [sink for sink in sinks if sink.name and sink.name not in SKIP_SINKS]


def label_for(sinks: list[SinkInfo], name: str) -> str:
    for sink in sinks:
        if sink.name == name and sink.description:
            return sink.description
    return name


def hardware_behind_easyeffects(link_text: str, sink_names: set[str]) -> str | None:
    """Return the real sink Easy Effects is playing into, if the link list shows one."""
    current = ""
    for raw in link_text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if not line.startswith("|"):
            current = line
            continue
        if not (line.startswith("|<-") or line.startswith("|->")):
            continue
        peer = line[3:].strip()
        ports = (current, peer)
        if not any(port.startswith("ee_soe_output_level:") for port in ports):
            continue
        for port in ports:
            if ":playback_" not in port:
                continue
            sink = port.split(":", 1)[0]
            if sink in sink_names and sink not in SKIP_SINKS:
                return sink
    return None


def resolve_choice(name: str, hardware: str | None) -> str | None:
    if not name or name == SINK_NAME:
        return None
    if name == EASY_EFFECTS_SINK:
        return hardware or None
    return name


def should_take_sound_at_login(default_sink: str) -> bool:
    """Login starts the sound only when Easy Effects does not already have it."""
    if not default_sink or default_sink == EASY_EFFECTS_SINK:
        return False
    return True


def skip_repeated_easyeffects_grab(default_sink: str, grabs: int) -> bool:
    """Stop after one move while Easy Effects still holds the default.

    A second move would take the sound back and forth at login.
    """
    return default_sink == EASY_EFFECTS_SINK and grabs >= 1


def fallback_sink(sinks: list[SinkInfo], saved: str, avoid: str = "") -> str:
    real = [sink for sink in real_sinks(sinks) if sink.name != avoid]
    for sink in real:
        if sink.name == saved:
            return sink.name
    for sink in real:
        if sink.running:
            return sink.name
    return real[0].name if real else ""


def decide(
    default_sink: str,
    sinks: list[SinkInfo],
    output_sink: str,
    followed: str,
    saved: str,
    easyeffects_hardware: str | None,
) -> Plan:
    """Pick the next move.

    follow: the user or switch-on-connect picked a new real output.
    repair: our playback stream is not on the output we already follow.
    fallback: that output disappeared, so use the saved one or the next real one.
    lost: no real output is left.
    steady: nothing should move.
    """
    names = {sink.name for sink in sinks}
    followed_ok = followed in names and followed not in SKIP_SINKS
    chosen = resolve_choice(default_sink, easyeffects_hardware)

    if chosen and chosen != followed:
        return Plan("follow", chosen)
    if followed_ok:
        if output_sink != followed:
            return Plan("repair", followed)
        return Plan("steady", followed)

    target = fallback_sink(sinks, saved, avoid=followed)
    if target:
        return Plan("fallback", target)
    return Plan("lost")


def parse_short_sinks(text: str) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2 and parts[0] and parts[1]:
            mapping[parts[0]] = parts[1]
    return mapping


def parse_sink_inputs(text: str, index_to_name: dict[str, str]) -> list[StreamInfo]:
    streams: list[StreamInfo] = []
    current: dict[str, str] | None = None

    def finish() -> None:
        if current is None:
            return
        sink_index = current.get("sink", "")
        streams.append(
            StreamInfo(
                index=current.get("index", ""),
                sink=index_to_name.get(sink_index, sink_index),
                node_name=current.get("node", ""),
                media_name=current.get("media", ""),
            )
        )

    for line in text.splitlines():
        if line.startswith("Sink Input #"):
            finish()
            current = {"index": line.split("#", 1)[1].strip()}
            continue
        if current is None:
            continue
        stripped = line.strip()
        if stripped.startswith("Sink:"):
            current["sink"] = stripped.split(":", 1)[1].strip()
        elif "=" in stripped and "node.name" in stripped:
            current["node"] = stripped.split("=", 1)[1].strip().strip('"')
        elif "=" in stripped and "media.name" in stripped:
            current["media"] = stripped.split("=", 1)[1].strip().strip('"')
    finish()
    return streams
