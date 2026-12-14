"""Reusable Piet I/O helpers (strings, characters, numbers, hex, fixed-width digits)."""

from __future__ import annotations

from .core import Widget, ops_widget, seq
from .flow import if_nonzero, repeat_loop
from .stack import add, div, dup, greater, mod, pop, push_const, push_const_ops, swap


def read_num() -> Widget:
    """Read signed integer from STDIN -> push onto stack."""
    return ops_widget([("in_num", None)])


def read_char() -> Widget:
    """Read Unicode character from STDIN -> push code point onto stack."""
    return ops_widget([("in_char", None)])


def out_num() -> Widget:
    """Pop integer from stack and print as decimal to STDOUT."""
    return ops_widget([("out_num", None)])


def out_char() -> Widget:
    """Pop code point from stack and print character to STDOUT."""
    return ops_widget([("out_char", None)])


def emit_char(ch: str) -> Widget:
    """Emit a single literal character to STDOUT."""
    if len(ch) != 1:
        raise ValueError(f"Expected single character, got {ch!r}")
    return ops_widget(push_const_ops(ord(ch)) + [("out_char", None)])


def emit_str(text: str) -> Widget:
    """Emit a literal ASCII/Unicode string to STDOUT."""
    ops = []
    for ch in text:
        ops.extend(push_const_ops(ord(ch)))
        ops.append(("out_char", None))
    return ops_widget(ops)


def emit_newline() -> Widget:
    return emit_char("\n")


def emit_hex_nibble() -> Widget:
    """Pop integer `d` in 0..15 and print lowercase hex digit ('0'..'9', 'a'..'f')."""
    # Stack: [d]
    # Check if d < 10 (i.e. 10 > d):
    # dup -> [d, d]; push 10 -> [d, d, 10]; swap -> [d, 10, d]; greater -> [d, 10 > d]
    cond = seq(dup(), push_const(10), swap(), greater())
    digit_branch = seq(push_const(48), add(), out_char())  # '0' + d
    alpha_branch = seq(push_const(87), add(), out_char())  # ('a' - 10) + d = 87 + d
    return seq(cond, if_nonzero(digit_branch, alpha_branch))


def emit_hex_from_entropy(num_nibbles: int) -> Widget:
    """Pop non-negative integer `r` and print `num_nibbles` lowercase hex digits."""
    if num_nibbles < 1:
        return pop()
    if num_nibbles <= 2:
        parts: list[Widget] = []
        for i in range(num_nibbles):
            if i < num_nibbles - 1:
                parts.append(seq(dup(), push_const(16), mod(), emit_hex_nibble(), push_const(16), div()))
            else:
                parts.append(seq(push_const(16), mod(), emit_hex_nibble()))
        return seq(*parts)

    # Compact loop for >= 3 nibbles: keep `r` below loop counter [r, count]
    step = seq(
        swap(),            # [rem, r]
        dup(),             # [rem, r, r]
        push_const(16),
        mod(),             # [rem, r, nibble]
        emit_hex_nibble(), # [rem, r]
        push_const(16),
        div(),             # [rem, r // 16]
        swap(),            # [r // 16, rem]
    )
    return seq(push_const(num_nibbles), repeat_loop(step), pop())


def emit_digit() -> Widget:
    """Pop integer `d` in 0..9 and print ASCII digit '0'..'9'."""
    return seq(push_const(48), add(), out_char())
