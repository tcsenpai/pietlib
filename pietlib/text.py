"""Reusable Piet lookup tables and alphabet character emitters.

Uses Piet's native `roll` instruction for branchless, 1-codel-tall O(1)-branch table lookups.
"""

from __future__ import annotations

from typing import Sequence

from .core import Op, Widget, ops_widget, seq, wrap_ops
from .flow import if_nonzero
from .io import out_char
from .stack import add, dup, greater, mul, not_, pop, push_const, push_const_ops, sub, swap


def lookup_table(values: Sequence[int]) -> Widget:
    """Branchless stack-table lookup: pops index `i` in 0..len(values)-1, pushes `values[i]`.

    Compiles to a single 1-codel-tall horizontal strip with zero control-flow branches,
    keeping both image dimensions and LLVM CFG size minimal.
    """
    n = len(values)
    if n == 0:
        raise ValueError("lookup_table requires at least one value")
    if n == 1:
        return ops_widget([("pop", None)] + push_const_ops(values[0]))

    ops: list[Op] = []
    # 1. Push table values in reverse order so values[0] sits on top:
    #    stack: [..., i, v_{n-1}, ..., v_1, v_0]
    for v in reversed(values):
        ops.extend(push_const_ops(v))

    # 2. Pull index `i` from depth n+1 to top: roll(depth=n+1, num_rolls=n)
    ops.extend(push_const_ops(n + 1))
    ops.extend(push_const_ops(n))
    ops.append(("roll", None))

    # 3. Roll the n table entries by `i`: stack [..., table..., n, i] -> roll -> values[i] on top
    ops.extend(push_const_ops(n))
    ops.extend([("push", 2), ("push", 1), ("roll", None)])  # swap -> [..., table..., n, i]
    ops.append(("roll", None))

    # 4. Bury values[i] under the remaining n-1 entries, then pop the n-1 entries
    ops.extend(push_const_ops(n))
    ops.append(("push", 1))
    ops.append(("roll", None))
    ops.extend([("pop", None)] * (n - 1))

    return wrap_ops(ops, max_row_width=400) if len(ops) > 250 else ops_widget(ops)


def lookup_char(alphabet: str, uppercase: bool = False) -> Widget:
    """Pops index `i` in 0..len(alphabet)-1, pushes ASCII code of `alphabet[i]`.

    Automatically subtracts the minimum code point when beneficial so table entries
    encode as tiny single-block constants, then adds the base offset once.
    """
    chars = alphabet.upper() if uppercase else alphabet
    codes = [ord(c) for c in chars]
    base = min(codes)
    if len(codes) >= 3 and base > 12:
        offsets = [c - base for c in codes]
        return seq(lookup_table(offsets), ops_widget(push_const_ops(base) + [("add", None)]))
    return lookup_table(codes)


def emit_from_alphabet(alphabet: str, uppercase: bool = False) -> Widget:
    """Pops index `i` in 0..len(alphabet)-1 and prints `alphabet[i]` to STDOUT."""
    return seq(lookup_char(alphabet, uppercase=uppercase), out_char())


def ascii_to_upper() -> Widget:
    """Pops lowercase ASCII char ('a'..'z') and pushes uppercase ('A'..'Z') (unchecked)."""
    return seq(ops_widget(push_const_ops(32)), sub())


def in_range(lo: int, hi: int) -> Widget:
    """Branchless inclusive range check: [x] -> [1 if lo <= x <= hi else 0]."""
    return seq(
        dup(),
        push_const(lo),
        swap(),
        greater(),
        not_(),              # [x, x >= lo]
        swap(),
        push_const(hi),
        greater(),
        not_(),              # [x >= lo, x <= hi]
        mul(),
    )


def is_digit() -> Widget:
    """[ch] -> [1 if '0' <= ch <= '9' else 0]."""
    return in_range(ord("0"), ord("9"))


def is_upper() -> Widget:
    """[ch] -> [1 if 'A' <= ch <= 'Z' else 0]."""
    return in_range(ord("A"), ord("Z"))


def is_lower() -> Widget:
    """[ch] -> [1 if 'a' <= ch <= 'z' else 0]."""
    return in_range(ord("a"), ord("z"))


def is_alpha() -> Widget:
    """[ch] -> [1 if ASCII letter else 0] (branchless)."""
    return seq(dup(), is_upper(), swap(), is_lower(), add())


def to_upper() -> Widget:
    """Safe branchless ASCII uppercase: leaves non-'a'..'z' characters unchanged."""
    return seq(dup(), is_lower(), push_const(32), mul(), sub())


def to_lower() -> Widget:
    """Safe branchless ASCII lowercase: leaves non-'A'..'Z' characters unchanged."""
    return seq(dup(), is_upper(), push_const(32), mul(), add())


def parse_hex_nibble() -> Widget:
    """Parse ASCII hex char ('0'-'9', 'a'-'f', 'A'-'F') to 0..15, or -1 if invalid."""
    parse_alpha = seq(
        dup(),
        in_range(ord("a"), ord("f")),
        if_nonzero(
            seq(push_const(87), sub()),
            seq(pop(), push_const(-1)),
        ),
    )
    return seq(
        to_lower(),
        dup(),
        is_digit(),
        if_nonzero(seq(push_const(48), sub()), parse_alpha),
    )
