"""Bilinear RLC biquads used by the Warm Bass equalizer.

Easy Effects asks the LSP parametric equalizer for RLC (BT) sections.
These are analog RLC cascades run through the bilinear transform, then
stored for PipeWire. PipeWire's raw biquad is

    H(z) = (b0 + b1 z^-1 + b2 z^-2) / (1 + a1 z^-1 + a2 z^-2)

which subtracts a1 and a2 in the difference equation. The design below
matches that form.

A hi-pass slope of xN is 2N poles (x2 is 24 dB/octave). Bells, shelves
and the other bands use N second-order sections. Sample rate is in Hz.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Biquad:
    b0: float
    b1: float
    b2: float
    a1: float
    a2: float

    def response_db(self, freq_hz: float, sample_rate: float) -> float:
        omega = 2.0 * math.pi * freq_hz / sample_rate
        z1 = complex(math.cos(omega), -math.sin(omega))
        z2 = z1 * z1
        num = self.b0 + self.b1 * z1 + self.b2 * z2
        den = 1.0 + self.a1 * z1 + self.a2 * z2
        mag = abs(num / den)
        if mag <= 0.0:
            return -200.0
        return 20.0 * math.log10(mag)

    def pole_radii(self) -> tuple[float, float]:
        # z^2 + a1 z + a2 = 0
        disc = complex(self.a1 * self.a1 - 4.0 * self.a2)
        root = disc ** 0.5
        z_a = (-self.a1 + root) / 2.0
        z_b = (-self.a1 - root) / 2.0
        return (abs(z_a), abs(z_b))


def db_to_linear(db: float) -> float:
    return 10.0 ** (db / 20.0)


def cascade_db(sections: list[Biquad], freq_hz: float, sample_rate: float) -> float:
    total = 0.0
    for section in sections:
        total += section.response_db(freq_hz, sample_rate)
    return total


def _bilinear(top: list[float], bottom: list[float], freq_hz: float, sample_rate: float) -> Biquad:
    kf = 1.0 / math.tan(math.pi * freq_hz / sample_rate)
    kf2 = kf * kf
    t0, t1, t2 = top[0], top[1] * kf, top[2] * kf2
    b0, b1, b2 = bottom[0], bottom[1] * kf, bottom[2] * kf2
    norm = 1.0 / (b0 + b1 + b2)
    if b2 != 0.0:
        nb0 = (t0 + t1 + t2) * norm
        nb1 = 2.0 * (t0 - t2) * norm
        nb2 = (t0 - t1 + t2) * norm
        na1 = 2.0 * (b2 - b0) * norm
        na2 = (b1 - b2 - b0) * norm
    else:
        nb0 = (t0 + t1) * norm
        nb1 = (t0 - t1) * norm
        nb2 = 0.0
        na1 = (b1 - b0) * norm
        na2 = 0.0
    return Biquad(nb0, nb1, nb2, -na1, -na2)


def highpass(freq_hz: float, quality: float, slope_steps: int, sample_rate: float) -> list[Biquad]:
    poles = slope_steps * 2
    k = 2.0 / (1.0 + quality)
    gain = 1.0
    sections: list[Biquad] = []
    remaining = poles
    while remaining >= 2:
        sections.append(_bilinear([0.0, 0.0, gain], [1.0, k, 1.0], freq_hz, sample_rate))
        gain = 1.0
        remaining -= 2
    if remaining:
        sections.append(_bilinear([0.0, gain, 0.0], [1.0, 1.0, 0.0], freq_hz, sample_rate))
    return sections


def bell(freq_hz: float, quality: float, gain_db: float, slope_steps: int, sample_rate: float) -> list[Biquad]:
    linear = db_to_linear(gain_db)
    fg = math.exp(math.log(linear) / slope_steps)
    angle = math.atan(fg)
    k = 2.0 * ((1.0 / fg) + fg) / (1.0 + (2.0 * quality) / slope_steps)
    kt = k * math.sin(angle)
    kb = k * math.cos(angle)
    section = _bilinear([1.0, kt, 1.0], [1.0, kb, 1.0], freq_hz, sample_rate)
    return [section for _ in range(slope_steps)]


def shelf(
    kind: str,
    freq_hz: float,
    quality: float,
    gain_db: float,
    slope_steps: int,
    sample_rate: float,
) -> list[Biquad]:
    linear = db_to_linear(gain_db)
    gain = math.sqrt(linear)
    fg = math.exp(math.log(gain) / (slope_steps * 2))
    k = 2.0 / (1.0 + quality)
    sections: list[Biquad] = []
    for index in range(slope_steps):
        if kind == "low":
            top = [fg, k, 1.0 / fg]
            bottom = [1.0 / fg, k, fg]
        elif kind == "high":
            top = [1.0 / fg, k, fg]
            bottom = [fg, k, 1.0 / fg]
        else:
            raise ValueError(kind)
        if index == 0:
            top = [value * gain for value in top]
        sections.append(_bilinear(top, bottom, freq_hz, sample_rate))
    return sections


def band_sections(
    band_type: str,
    freq_hz: float,
    quality: float,
    gain_db: float,
    slope_steps: int,
    sample_rate: float,
) -> list[Biquad]:
    if band_type == "highpass":
        return highpass(freq_hz, quality, slope_steps, sample_rate)
    if band_type == "bell":
        return bell(freq_hz, quality, gain_db, slope_steps, sample_rate)
    if band_type == "lowshelf":
        return shelf("low", freq_hz, quality, gain_db, slope_steps, sample_rate)
    if band_type == "highshelf":
        return shelf("high", freq_hz, quality, gain_db, slope_steps, sample_rate)
    raise ValueError(band_type)
