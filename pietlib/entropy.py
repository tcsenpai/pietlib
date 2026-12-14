"""Reusable Piet helpers for consuming external OS entropy via STDIN."""

from __future__ import annotations

from .core import Widget, seq
from .io import read_num
from .stack import div, dup, mod, push_const, swap


def read_entropy_mod(radix: int) -> Widget:
    """Read an external entropy integer from STDIN and push `val mod radix` (0..radix-1)."""
    if radix < 1:
        raise ValueError("radix must be >= 1")
    return seq(read_num(), push_const(radix), mod())


def split_entropy(radix: int) -> Widget:
    """Split a non-negative entropy integer `r` on top of stack into `[..., r // radix, r % radix]`.

    Top of stack after execution is `r % radix` (in `0..radix-1`); remaining entropy
    `r // radix` sits right beneath it ready for subsequent extractions.
    """
    if radix < 1:
        raise ValueError("radix must be >= 1")
    # [r] -> dup -> [r, r] -> push radix -> [r, r, radix] -> div -> [r, r//radix]
    # Wait: better compute remainder on top!
    # [r] -> dup, push radix, div -> [r, q] -> swap -> [q, r] -> push radix, mod -> [q, rem]
    return seq(
        dup(),
        push_const(radix),
        div(),
        swap(),
        push_const(radix),
        mod(),
    )
