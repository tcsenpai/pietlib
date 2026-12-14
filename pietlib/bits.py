"""Bitwise operations emulated in Piet via compact loops and pure arithmetic.

All 32-bit operations normalize unsigned values safely for interpreters (like stock npiet)
where `roll` sign-extends values >= 2^31 and `%` uses C truncated remainder.
"""

from __future__ import annotations

from .core import Widget, empty_widget, seq
from .entropy import split_entropy
from .flow import repeat_loop
from .stack import add, div, dup, mod, mul, not_, pop, push_const, roll, sub, swap


def mask_bits(bits: int) -> Widget:
    """[x] -> [x mod 2^bits] in [0, 2^bits - 1], even if x is negative on C-mod interpreters."""
    if bits < 1:
        raise ValueError("bits must be >= 1")
    m = 1 << bits
    return seq(push_const(m), mod(), push_const(m), add(), push_const(m), mod())


def u32() -> Widget:
    """Normalize top of stack to unsigned 32-bit [0, 2^32 - 1]."""
    return mask_bits(32)


def shl(shift: int) -> Widget:
    """[x] -> [x << shift] (unmasked; compose with mask_bits if needed)."""
    if shift < 0:
        raise ValueError("shift must be >= 0")
    if shift == 0:
        return empty_widget()
    return seq(push_const(1 << shift), mul())


def shr(shift: int) -> Widget:
    """[x] -> [x >> shift] for non-negative x."""
    if shift < 0:
        raise ValueError("shift must be >= 0")
    if shift == 0:
        return empty_widget()
    return seq(push_const(1 << shift), div())


def shr_u32(shift: int) -> Widget:
    """Unsigned 32-bit logical right shift: [x] -> [(x & 0xFFFFFFFF) >> shift]."""
    if shift < 0:
        raise ValueError("shift must be >= 0")
    if shift == 0:
        return u32()
    return seq(u32(), push_const(1 << shift), div())


def not_bits(bits: int) -> Widget:
    """[x] -> [(2^bits - 1) - (x mod 2^bits)] (bitwise NOT over `bits` width)."""
    if bits < 1:
        raise ValueError("bits must be >= 1")
    return seq(mask_bits(bits), push_const((1 << bits) - 1), swap(), sub())


def rotr_bits(bits: int, shift: int) -> Widget:
    """[x] -> [ROTR_bits(x, shift)] using pure arithmetic (zero loops)."""
    if bits < 1:
        raise ValueError("bits must be >= 1")
    k = shift % bits
    if k == 0:
        return mask_bits(bits)
    # Normalize unsigned first so bit (bits-1) is never negative on div/mod.
    # Avoid rolling x >= 2^31 through npiet's 32-bit int val by keeping x in slot 1:
    # dup -> [x, x]; push 2^k, div -> [x, hi]; swap (val=hi < 2^(bits-1)!) -> [hi, x];
    # push 2^k, mod -> [hi, lo]; push 2^(bits-k), mul -> add!
    return seq(
        mask_bits(bits),
        dup(),
        push_const(1 << k),
        div(),
        swap(),
        push_const(1 << k),
        mod(),
        push_const(1 << (bits - k)),
        mul(),
        add(),
    )


def rotl_bits(bits: int, shift: int) -> Widget:
    """[x] -> [ROTL_bits(x, shift)] using pure arithmetic (zero loops)."""
    if bits < 1:
        raise ValueError("bits must be >= 1")
    k = shift % bits
    if k == 0:
        return mask_bits(bits)
    return rotr_bits(bits, bits - k)


def _bitwise_op_narrow(bits: int, bit_combine: Widget) -> Widget:
    """Bitwise binary op over `bits <= 30` non-negative integers: [a, b] -> [a op b]."""
    step = seq(
        roll(5, 4),          # [b, acc, p, rem, a]
        split_entropy(2),    # [b, acc, p, rem, a', ba]
        roll(6, 1),          # [ba, b, acc, p, rem, a']
        roll(6, 1),          # [a', ba, b, acc, p, rem]
        roll(4, 3),          # [a', ba, acc, p, rem, b]
        split_entropy(2),    # [a', ba, acc, p, rem, b', bb]
        roll(6, 5),          # [a', acc, p, rem, b', bb, ba]
        bit_combine,         # [a', acc, p, rem, b', bit]
        swap(),              # [a', acc, p, rem, bit, b']
        roll(5, 1),          # [a', b', acc, p, rem, bit]
        roll(3, 2),          # [a', b', acc, rem, bit, p]
        dup(),               # [a', b', acc, rem, bit, p, p]
        roll(4, 1),          # [a', b', acc, p, rem, bit, p]
        mul(),               # [a', b', acc, p, rem, bit*p]
        roll(4, 3),          # [a', b', p, rem, bit*p, acc]
        add(),               # [a', b', p, rem, acc']
        roll(3, 1),          # [a', b', acc', p, rem]
        swap(),              # [a', b', acc', rem, p]
        dup(),
        add(),               # [a', b', acc', rem, 2*p]
        swap(),              # [a', b', acc', 2*p, rem]
    )

    return seq(
        push_const(0),       # acc = 0
        push_const(1),       # p = 1
        push_const(bits),    # count = bits
        repeat_loop(step),   # [a_end, b_end, acc, p_end]
        pop(),               # [a_end, b_end, acc]
        roll(3, 1),          # [acc, a_end, b_end]
        pop(),
        pop(),               # [acc]
    )


def _bitwise_op(bits: int, bit_combine: Widget) -> Widget:
    """Bitwise binary op over arbitrary width `bits`: [a, b] -> [(a op b) mod 2^bits].

    For `bits > 16`, splits operands into two halves (<= 16 bits each) so no value >= 2^31
    ever passes through npiet's 32-bit-int `roll` implementation.
    """
    if bits < 1:
        raise ValueError("bits must be >= 1")
    if bits <= 16:
        return seq(
            mask_bits(bits),
            swap(),
            mask_bits(bits),
            swap(),
            _bitwise_op_narrow(bits, bit_combine),
        )

    lo_bits = bits // 2
    hi_bits = bits - lo_bits
    base = 1 << lo_bits

    # Input: [a, b]
    # Normalize b, split b into [b_hi, b_lo] (both < 2^16!)
    # Notice: roll(3, 2) pulls `a` through `val`, which on npiet could sign-extend `a`,
    # SO normalize `a` AFTER pulling `a` to the top!!
    # Trace:
    #   [a, b] -> mask(bits) -> split(base) -> [a, b_hi, b_lo]
    #   -> roll(3, 2) -> [b_hi, b_lo, a] -> mask(bits) -> split(base) -> [b_hi, b_lo, a_hi, a_lo]
    #   Now ALL 4 values are < 2^16!
    #   -> roll(3, 2) -> [b_hi, a_hi, a_lo, b_lo]
    #   -> _bitwise_op_narrow(lo_bits) -> [b_hi, a_hi, res_lo]
    #   -> roll(3, 1) -> [res_lo, b_hi, a_hi]
    #   -> _bitwise_op_narrow(hi_bits) -> [res_lo, res_hi]
    #   -> push base, mul, add -> [res_hi * base + res_lo]
    return seq(
        mask_bits(bits),
        split_entropy(base),
        roll(3, 2),
        mask_bits(bits),
        split_entropy(base),
        roll(3, 2),
        _bitwise_op_narrow(lo_bits, bit_combine),
        roll(3, 1),
        _bitwise_op_narrow(hi_bits, bit_combine),
        push_const(base),
        mul(),
        add(),
    )


def xor_bits(bits: int) -> Widget:
    """[a, b] -> [(a ^ b) mod 2^bits]."""
    return _bitwise_op(bits, seq(add(), push_const(2), mod()))


def and_bits(bits: int) -> Widget:
    """[a, b] -> [(a & b) mod 2^bits]."""
    return _bitwise_op(bits, mul())


def or_bits(bits: int) -> Widget:
    """[a, b] -> [(a | b) mod 2^bits]."""
    return _bitwise_op(bits, seq(add(), not_(), not_()))


def xor_low_byte() -> Widget:
    """Fast [word, byte] -> [word ^ (byte & 0xFF)] using only an 8-bit XOR on the low byte."""
    # [w, b] -> push 256, mod -> swap -> [b', w] -> u32 -> split(256) -> [b', w_hi, w_lo]
    # (w_hi < 2^24, w_lo < 256, b' < 256 -> all safe for roll!)
    return seq(
        mask_bits(8),
        swap(),
        u32(),
        split_entropy(256),
        roll(3, 2),
        xor_bits(8),
        swap(),
        push_const(256),
        mul(),
        add(),
    )
