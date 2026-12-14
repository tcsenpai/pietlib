"""Reusable Piet I/O helpers (strings, characters, numbers, hex, fixed-width digits)."""

from __future__ import annotations

from .core import Widget, ops_widget, seq
from .flow import if_nonzero, repeat_loop, while_loop
from .stack import add, div, dup, greater, mod, mul, not_, pop, push_const, push_const_ops, roll, sub, swap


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


def emit_binary(bits: int) -> Widget:
    """Pop non-negative integer `x` and print `bits` binary digits ('0'/'1') MSB-first.

    For `bits > 16`, splits into two <=16-bit halves so values >= 2^31 stay safe on npiet.
    """
    if bits < 1:
        return pop()
    if bits > 16:
        lo = bits // 2
        hi = bits - lo
        base = 1 << lo
        return seq(
            dup(),
            push_const(base),
            div(),
            swap(),
            push_const(base),
            mod(),
            swap(),
            emit_binary(hi),
            emit_binary(lo),
        )

    init_d = 1 << (bits - 1)
    step = seq(
        roll(3, 2),          # [d, rem, x]
        dup(),               # [d, rem, x, x]
        roll(4, 3),          # [rem, x, x, d]
        dup(),               # [rem, x, x, d, d]
        roll(5, 1),          # [d, rem, x, x, d]
        div(),               # [d, rem, x, x // d]
        push_const(2),
        mod(),               # [d, rem, x, bit]
        emit_digit(),        # [d, rem, x]
        roll(3, 2),          # [rem, x, d]
        push_const(2),
        div(),               # [rem, x, d // 2]
        roll(3, 2),          # [x, d // 2, rem]
    )
    return seq(push_const(init_d), push_const(bits), repeat_loop(step), pop(), pop())


def emit_str_z() -> Widget:
    """Pop and print null-terminated characters from top of stack until 0 (consumes the 0)."""
    return seq(while_loop(dup(), out_char()), pop())


def read_until(delim: int = 10) -> Widget:
    """Read characters via `in_char` until `ch == delim`, pushing `[c1, ..., cn, count]`."""
    cond = seq(dup(), push_const(delim), sub())
    body = seq(swap(), push_const(1), add(), read_char())
    return seq(push_const(0), read_char(), while_loop(cond, body), pop())


def parse_uint_line() -> Widget:
    """Parse an unsigned decimal integer from STDIN via `in_char` until the first non-digit.

    Consumes the terminating delimiter (e.g. '\\n' or space) and pushes the parsed integer.
    Avoids `in_num` prompt/line-buffering differences between npiet and pietcc.
    """
    # Check digit on top ch without destroying it: dup, in_range('0', '9')
    cond = seq(
        dup(),
        dup(),
        push_const(ord("0")),
        swap(),
        greater(),
        not_(),
        swap(),
        push_const(ord("9")),
        greater(),
        not_(),
        mul(),
    )
    # Stack: [acc, ch] -> [acc * 10 + (ch - 48), next_ch]
    body = seq(
        push_const(ord("0")),
        sub(),               # [acc, digit]
        swap(),              # [digit, acc]
        push_const(10),
        mul(),               # [digit, acc*10]
        add(),               # [acc']
        read_char(),         # [acc', next_ch]
    )
    return seq(push_const(0), read_char(), while_loop(cond, body), pop())
