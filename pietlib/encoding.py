"""Encoding helpers for Piet: hex (MSB-first fixed width), Base32, and Base64."""

from __future__ import annotations

from .bits import u32
from .core import Widget, seq
from .entropy import split_entropy
from .flow import repeat_loop
from .io import emit_hex_nibble
from .stack import add, div, dup, mod, mul, pop, push_const, roll, swap
from .text import emit_from_alphabet

BASE32_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
BASE64_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"


def emit_hex_fixed(num_nibbles: int) -> Widget:
    """Pop non-negative integer `x` and print exactly `num_nibbles` lowercase hex digits MSB-first.

    Examples: emit_hex_fixed(2) prints a byte (00..ff); emit_hex_fixed(8) prints a u32 digest word.
    """
    if num_nibbles < 1:
        return pop()

    # Phase 1: push `num_nibbles` nibbles onto stack LSB-first so MSB ends up on top!
    # Stack during extract loop: [x, n0, ..., count] — easier: keep x on top below count!
    # Wait: if we push each nibble BELOW x? Even simpler:
    # Start [x, count=num_nibbles]. Wait: in Piet's LIFO stack, if we extract LSB-first and
    # leave nibbles ABOVE a sentinel? No, repeat_loop keeps `rem` on top!
    # Trick: keep `x` on top of stack inside a manual while_loop, OR push nibbles directly
    # using a fixed divisor `d = 16^(num_nibbles - 1)` dividing down by 16 each iteration!
    # CHECK THAT:
    #   Stack: [x, d, rem]
    #   Each step:
    #     1. Pull x (depth 3): roll(3, 2) -> [d, rem, x]
    #     2. Copy d (depth 3): roll(3, 2) -> [rem, x, d]; dup -> [rem, x, d, d]; roll(4, 1) -> [d, rem, x, d]
    #     3. q = x // d, r = x % d:
    #        Wait: stack [d, rem, x, d] -> over? We have [x, d] on top!
    #        dup -> [d, rem, x, d, d]; roll(3, 2) -> [d, rem, d, d, x]; swap -> [d, rem, d, x, d] -> div?
    #        Even simpler: [x, d, rem]:
    #          roll(3, 2) -> [d, rem, x]
    #          dup -> [d, rem, x, x]
    #          roll(4, 3) -> [rem, x, x, d]
    #          dup -> [rem, x, x, d, d]
    #          roll(5, 1) -> [d, rem, x, x, d]   # d saved at depth 5
    #          div -> [d, rem, x, q]             # q = x // d
    #          push 16, mod, emit_hex_nibble()   # prints MSB nibble! stack: [d, rem, x]
    #          roll(3, 2) -> [rem, x, d]         # pull d
    #          push 16, div                      # d' = d // 16
    #          roll(3, 1) -> [d', rem, x]        # Wait: keep [x, d', rem]!
    #          -> roll(3, 2) -> [rem, x, d'] -> roll(3, 2) -> [x, d', rem]!
    #   CHECK: We don't even need x % d because (x // d) % 16 extracts the exact nibble!!
    #   Verify x = 0x1a3f, d = 4096 (16^3):
    #     step 1 (d=4096): (0x1a3f // 4096) % 16 = 0x1 -> prints '1', d' = 256
    #     step 2 (d=256):  (0x1a3f // 256)  % 16 = 0xa -> prints 'a', d' = 16
    #     step 3 (d=16):   (0x1a3f // 16)   % 16 = 0x3 -> prints '3', d' = 1
    #     step 4 (d=1):    (0x1a3f // 1)    % 16 = 0xf -> prints 'f', d' = 0
    #   ZERO extra remainder math! Works for ANY num_nibbles up to 15 (fits in i64)!
    init_d = 1 << (4 * (num_nibbles - 1))
    step = seq(
        roll(3, 2),          # [d, rem, x]
        dup(),               # [d, rem, x, x]
        roll(4, 3),          # [rem, x, x, d]
        dup(),               # [rem, x, x, d, d]
        roll(5, 1),          # [d, rem, x, x, d]
        div(),               # [d, rem, x, x // d]
        push_const(16),
        mod(),               # [d, rem, x, nibble]
        emit_hex_nibble(),   # [d, rem, x]
        roll(3, 2),          # [rem, x, d]
        push_const(16),
        div(),               # [rem, x, d // 16]
        roll(3, 2),          # [x, d // 16, rem]
    )
    return seq(
        push_const(init_d),
        push_const(num_nibbles),
        repeat_loop(step),   # [x, 0]
        pop(),
        pop(),
    )


def emit_hex_byte() -> Widget:
    """Pop byte (0..255) and print 2 lowercase hex digits MSB-first (00..ff)."""
    return emit_hex_fixed(2)


def emit_hex_u32() -> Widget:
    """Pop 32-bit unsigned integer and print 8 lowercase hex digits MSB-first.

    Splits into two 16-bit halves (< 65536) after normalizing unsigned 32-bit so bit 31
    never suffers signed 32-bit truncation inside npiet's `roll`.
    """
    return seq(
        u32(),
        split_entropy(65536),  # [hi16, lo16]
        swap(),                # [lo16, hi16]
        emit_hex_fixed(4),     # prints hi16
        emit_hex_fixed(4),     # prints lo16
    )


def emit_base32_char() -> Widget:
    """Pop 5-bit value (0..31) and print RFC 4648 Base32 character."""
    return emit_from_alphabet(BASE32_ALPHABET)


def emit_base64_char() -> Widget:
    """Pop 6-bit value (0..63) and print RFC 4648 Base64 character."""
    return emit_from_alphabet(BASE64_ALPHABET)


def emit_base64_triple() -> Widget:
    """Pop 3 bytes [b0, b1, b2] (b2 on top) and print 4 RFC 4648 Base64 characters."""
    # Pack 24-bit integer: v = ((b0 * 256) + b1) * 256 + b2
    # Then print 4 6-bit groups MSB-first using divisor 64^3 = 262144 -> // 64
    pack = seq(
        roll(3, 2),          # [b1, b2, b0]
        push_const(256),
        mul(),               # [b1, b2, b0<<8]
        roll(3, 2),          # [b2, b0<<8, b1]
        add(),               # [b2, (b0<<8)+b1]
        push_const(256),
        mul(),               # [b2, (b0<<16)+(b1<<8)]
        add(),               # [v24]
    )
    step = seq(
        roll(3, 2),          # [d, rem, v]
        dup(),               # [d, rem, v, v]
        roll(4, 3),          # [rem, v, v, d]
        dup(),               # [rem, v, v, d, d]
        roll(5, 1),          # [d, rem, v, v, d]
        div(),               # [d, rem, v, v // d]
        push_const(64),
        mod(),               # [d, rem, v, sextet]
        emit_base64_char(),  # [d, rem, v]
        roll(3, 2),          # [rem, v, d]
        push_const(64),
        div(),               # [rem, v, d // 64]
        roll(3, 2),          # [v, d // 64, rem]
    )
    return seq(
        pack,
        push_const(262144),  # 64^3
        push_const(4),
        repeat_loop(step),
        pop(),
        pop(),
    )
