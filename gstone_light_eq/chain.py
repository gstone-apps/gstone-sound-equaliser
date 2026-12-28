"""Render the PipeWire filter-chain for one preset."""

from __future__ import annotations

from gstone_light_eq.biquad import band_sections, db_to_linear
from gstone_light_eq.preset import (
    BASE_BANDS,
    BASS_OUTPUT_DB,
    EQ_OUTPUT_DB,
    LIMITER_INPUT_DB,
    LIMITER_OUTPUT_DB,
    LIMITER_RELEASE_ASKED_MS,
    LIMITER_RELEASE_MS,
    Preset,
    balance_gains,
)

SINK_NAME = "gstone_light_eq_sink"
OUTPUT_NAME = "gstone_light_eq_output"
MEDIA_NAME = "gStone Sound Equaliser"
# A chain that is already running still uses an older media name. Treat it as ours.
LEGACY_MEDIA_NAME = "gStone Light EQ"
PREVIOUS_MEDIA_NAME = "Light EQ"
SAMPLE_RATES = (44100, 48000, 96000)

BASS_URI = "http://calf.sourceforge.net/plugins/BassEnhancer"
COMPRESSOR_URI = "http://lsp-plug.in/plugins/lv2/sc_compressor_stereo"
LIMITER_URI = "http://lsp-plug.in/plugins/lv2/sc_limiter_stereo"


def _fmt(value: float) -> str:
    return f"{value:.10g}"


def _spa_quoted(value: str) -> str:
    """Quote a PipeWire config string. Reject newlines; escape quotes and backslashes."""
    if "\n" in value or "\r" in value:
        raise ValueError("A PipeWire name cannot contain a newline.")
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _bq_node(name: str, sections_by_rate: dict[int, object]) -> str:
    lines = [
        "                    {",
        "                        type = builtin",
        f"                        name = {name}",
        "                        label = bq_raw",
        "                        config = {",
        "                            coefficients = [",
    ]
    for rate, section in sections_by_rate.items():
        lines.append(
            "                                { rate = "
            f"{rate} b0 = {_fmt(section.b0)} b1 = {_fmt(section.b1)} "
            f"b2 = {_fmt(section.b2)} a0 = 1 a1 = {_fmt(section.a1)} "
            f"a2 = {_fmt(section.a2)} }}"
        )
    lines += [
        "                            ]",
        "                        }",
        "                    }",
    ]
    return "\n".join(lines)


def _mixer(name: str, gain: float) -> str:
    return "\n".join(
        [
            "                    {",
            "                        type = builtin",
            f"                        name = {name}",
            "                        label = mixer",
            "                        control = {",
            f'                            "Gain 1" = {_fmt(gain)}',
            "                        }",
            "                    }",
        ]
    )


def _control_block(values: dict[str, float]) -> str:
    lines = ["                        control = {"]
    for key, value in values.items():
        lines.append(f'                            "{key}" = {_fmt(value)}')
    lines.append("                        }")
    return "\n".join(lines)


def eq_sections(preset: Preset, sample_rate: int) -> list[tuple[str, object]]:
    """Named biquad sections for one channel, in chain order."""
    named: list[tuple[str, object]] = []
    for index, band in enumerate(BASE_BANDS):
        sections = band_sections(
            band["type"],
            band["frequency"],
            band["q"],
            preset.band_gain_db(band),
            band["slope"],
            sample_rate,
        )
        for part, section in enumerate(sections):
            named.append((f"eq{index}_{part}", section))
    return named


def render_conf(preset: Preset, target_sink: str | None) -> str:
    """Full filter-chain drop-in. target_sink is where playback is linked."""
    left_gain, right_gain = balance_gains(preset.balance)
    per_rate = {rate: eq_sections(preset, rate) for rate in SAMPLE_RATES}
    names = [name for name, _section in per_rate[SAMPLE_RATES[0]]]

    nodes: list[str] = []
    for channel in ("l", "r"):
        for name in names:
            by_rate = {rate: dict(per_rate[rate])[name] for rate in SAMPLE_RATES}
            nodes.append(_bq_node(f"{name}_{channel}", by_rate))

    nodes.append(_mixer("eq_gain_l", db_to_linear(EQ_OUTPUT_DB)))
    nodes.append(_mixer("eq_gain_r", db_to_linear(EQ_OUTPUT_DB)))
    nodes.append(
        "\n".join(
            [
                "                    {",
                "                        type = lv2",
                "                        name = bass",
                f'                        plugin = "{BASS_URI}"',
                _control_block(
                    {
                        # Easy Effects treats amount as dB on this port.
                        "amount": db_to_linear(4.0),
                        "drive": 8.5,
                        "freq": 120.0,
                        "floor": 35.0,
                        "blend": 1.5,
                        "floor_active": 1.0,
                        "listen": 0.0,
                        "bypass": 0.0,
                    }
                ),
                "                    }",
            ]
        )
    )
    nodes.append(_mixer("bass_gain_l", db_to_linear(BASS_OUTPUT_DB)))
    nodes.append(_mixer("bass_gain_r", db_to_linear(BASS_OUTPUT_DB)))
    quiet = db_to_linear(-80.01)
    nodes.append(
        "\n".join(
            [
                "                    {",
                "                        type = lv2",
                "                        name = comp",
                f'                        plugin = "{COMPRESSOR_URI}"',
                _control_block(
                    {
                        "enabled": 1.0,
                        "cm": 0.0,
                        "at": 20.0,
                        "rt": 140.0,
                        "al": db_to_linear(preset.comp_threshold_db),
                        "cr": 2.0,
                        "kn": db_to_linear(-6.0),
                        "mk": db_to_linear(3.0),
                        "sct": 0.0,
                        "scm": 1.0,
                        "scs": 0.0,
                        "scr": 10.0,
                        "sla": 0.0,
                        "shpm": 1.0,
                        "shpf": 90.0,
                        "slpm": 0.0,
                        "ssplit": 0.0,
                        "cdr": quiet,
                        "cwt": 1.0,
                        "rrl": quiet,
                        "bth": db_to_linear(-72.0),
                        "bsa": db_to_linear(6.0),
                    }
                ),
                "                    }",
            ]
        )
    )
    nodes.append(_mixer("lim_in_l", db_to_linear(LIMITER_INPUT_DB)))
    nodes.append(_mixer("lim_in_r", db_to_linear(LIMITER_INPUT_DB)))
    nodes.append(
        "\n".join(
            [
                "                    {",
                "                        type = lv2",
                "                        name = lim",
                f'                        plugin = "{LIMITER_URI}"',
                _control_block(
                    {
                        "enabled": 1.0,
                        "mode": 0.0,
                        "lk": 5.0,
                        "at": 5.0,
                        # Plugin maximum is 20 ms. The preset asks for 80 ms.
                        "rt": LIMITER_RELEASE_MS,
                        "th": db_to_linear(-1.5),
                        "alr": 0.0,
                        "boost": 0.0,
                        "slink": 100.0,
                        "ovs": 0.0,
                        "dith": 0.0,
                        "extsc": 0.0,
                    }
                ),
                "                    }",
            ]
        )
    )
    nodes.append(_mixer("lim_out_l", db_to_linear(LIMITER_OUTPUT_DB) * left_gain))
    nodes.append(_mixer("lim_out_r", db_to_linear(LIMITER_OUTPUT_DB) * right_gain))

    links: list[str] = []
    for channel in ("l", "r"):
        chain = [f"{name}_{channel}" for name in names]
        for source, dest in zip(chain, chain[1:]):
            links.append(f'                    {{ output = "{source}:Out" input = "{dest}:In" }}')
        links.append(
            f'                    {{ output = "{chain[-1]}:Out" input = "eq_gain_{channel}:In 1" }}'
        )
        links.append(
            f'                    {{ output = "eq_gain_{channel}:Out" input = "bass:in_{channel}" }}'
        )
        links.append(
            f'                    {{ output = "bass:out_{channel}" input = "bass_gain_{channel}:In 1" }}'
        )
        links.append(
            f'                    {{ output = "bass_gain_{channel}:Out" input = "comp:in_{channel}" }}'
        )
        links.append(
            f'                    {{ output = "comp:out_{channel}" input = "lim_in_{channel}:In 1" }}'
        )
        links.append(
            f'                    {{ output = "lim_in_{channel}:Out" input = "lim:in_{channel}" }}'
        )
        links.append(
            f'                    {{ output = "lim:out_{channel}" input = "lim_out_{channel}:In 1" }}'
        )

    if target_sink:
        target_line = f"                target.object = {_spa_quoted(target_sink)}"
    else:
        target_line = "                # target.object is filled in when Light EQ is switched on"

    header = "\n".join(
        [
            "# Light EQ v1.10",
            "# Chain: RLC (BT) biquads, bass enhancer, compressor, limiter.",
            "# Equalizer output gain is -6 dB. Left and right use the same bands.",
            f"# Compressor threshold is {preset.comp_threshold_db:.0f} dB.",
            "# Hi-pass 30 Hz slope x2 is two second-order sections (24 dB/octave).",
            (
                f"# Limiter release is {LIMITER_RELEASE_MS:.0f} ms. "
                f"The preset asks for {LIMITER_RELEASE_ASKED_MS:.0f} ms and the "
                "installed limiter port stops at 20 ms."
            ),
            "# The panel writes this into the PipeWire filter-chain config when Light EQ is switched on.",
            "# A later change of headphones moves the playback stream live and does not reload this file.",
            "",
        ]
    )
    body = "\n".join(
        [
            "context.modules = [",
            "    { name = libpipewire-module-filter-chain",
            "        args = {",
            f'            node.description = "{MEDIA_NAME}"',
            f'            media.name = "{MEDIA_NAME}"',
            "            filter.graph = {",
            "                nodes = [",
            "\n".join(nodes),
            "                ]",
            "                links = [",
            "\n".join(links),
            "                ]",
            '                inputs = [ "eq0_0_l:In" "eq0_0_r:In" ]',
            '                outputs = [ "lim_out_l:Out" "lim_out_r:Out" ]',
            "            }",
            "            capture.props = {",
            f'                node.name = "{SINK_NAME}"',
            f'                node.description = "{MEDIA_NAME}"',
            "                media.class = Audio/Sink",
            "                audio.position = [ FL FR ]",
            "            }",
            "            playback.props = {",
            f'                node.name = "{OUTPUT_NAME}"',
            "                audio.position = [ FL FR ]",
            "                node.passive = true",
            "                stream.dont-remix = true",
            target_line,
            "            }",
            "        }",
            "    }",
            "]",
            "",
        ]
    )
    return header + body


def live_controls(preset: Preset, rate: int) -> list[tuple[str, float]]:
    """Port names and values PipeWire can apply without restarting the chain.

    The graph finds a port written as node:port, including mixer gains.
    """
    pairs: list[tuple[str, float]] = []
    left, right = balance_gains(preset.balance)
    for channel, side in (("l", left), ("r", right)):
        for name, coeff in eq_sections(preset, rate):
            pairs.extend(
                [
                    (f"{name}_{channel}:b0", coeff.b0),
                    (f"{name}_{channel}:b1", coeff.b1),
                    (f"{name}_{channel}:b2", coeff.b2),
                    (f"{name}_{channel}:a0", 1.0),
                    (f"{name}_{channel}:a1", coeff.a1),
                    (f"{name}_{channel}:a2", coeff.a2),
                ]
            )
        pairs.append((f"lim_out_{channel}:Gain 1", db_to_linear(LIMITER_OUTPUT_DB) * side))
    return pairs


def compressor_control(preset: Preset) -> tuple[str, float]:
    """Threshold port for the running compressor. Late Night uses a lower value."""
    return ("comp:al", db_to_linear(preset.comp_threshold_db))
