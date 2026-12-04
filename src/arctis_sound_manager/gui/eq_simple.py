# SPDX-License-Identifier: GPL-3.0-or-later
"""The Equalizer's Simple view: plain-named presets on top of the Bass / Voice /
Treble macro sliders.

No new sound engine. Each preset is just three numbers in dB, the same three
numbers the macro sliders already hold (and already save, and already apply to
PipeWire). Picking a preset moves those sliders.
"""
from __future__ import annotations

# key -> (English fallback name, English fallback one-liner, (bass, voice, treble) in dB)
# Keys are looked up in en.ini as eq_simple_<key> / eq_simple_<key>_hint.
SIMPLE_PRESETS: dict[str, tuple[str, str, tuple[float, float, float]]] = {
    "natural":  ("Natural", "No changes. Puts the sliders back to zero.", (0.0, 0.0, 0.0)),
    "bass":     ("More bass", "Stronger low thumps. Good for games and music.", (6.0, 0.0, 0.0)),
    "voices":   ("Clearer voices", "Makes talking easier to hear.", (-1.0, 5.0, 1.0)),
    "bright":   ("Brighter", "Sharper high sounds, like cymbals and footsteps.", (0.0, 0.0, 5.0)),
    "warm":     ("Warm and soft", "Less harsh. Easy on the ears.", (3.0, 0.0, -3.0)),
    "movie":    ("Movie night", "Deep booms and clear speech.", (5.0, 2.0, 3.0)),
}


def matching_preset(bass: float, voice: float, treble: float) -> str | None:
    """Key of the simple preset whose three values equal the sliders, else None."""
    for key, (_name, _hint, (b, v, t)) in SIMPLE_PRESETS.items():
        if abs(bass - b) < 0.05 and abs(voice - v) < 0.05 and abs(treble - t) < 0.05:
            return key
    return None
