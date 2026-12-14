"""Encoding & decoding helpers for Piet: Hex, Base32, Base64 (with padding), and Base58."""

from __future__ import annotations

from .bits import u32
from .core import Widget, empty_widget, seq, wrap_widgets
from .entropy import split_entropy
from .flow import if_nonzero, repeat_loop, while_loop
from .io import emit_char, emit_hex_nibble, emit_str
from .math import eq, neq
from .stack import (
    add,
    div,
    drop_n,
    dup,
    dup2,
    greater,
    mod,
    mul,
    not_,
    pick,
    pop,
    push_const,
    reverse_n,
    roll,
    sub,
    swap,
)
from .text import emit_from_alphabet, in_range, parse_hex_nibble

BASE32_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
BASE64_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


# ---------------------------------------------------------------------------
# Hex encoding & decoding
# ---------------------------------------------------------------------------


def emit_hex_fixed(num_nibbles: int) -> Widget:
    """Pop non-negative integer `x` and print exactly `num_nibbles` lowercase hex digits MSB-first."""
    if num_nibbles < 1:
        return pop()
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
        repeat_loop(step),
        pop(),
        pop(),
    )


def emit_hex_byte() -> Widget:
    """Pop byte (0..255) and print 2 lowercase hex digits MSB-first (00..ff)."""
    return emit_hex_fixed(2)


def emit_hex_u32() -> Widget:
    """Pop 32-bit unsigned integer and print 8 lowercase hex digits MSB-first (npiet-safe)."""
    return seq(
        u32(),
        split_entropy(65536),
        swap(),
        emit_hex_fixed(4),
        emit_hex_fixed(4),
    )


def decode_hex_byte() -> Widget:
    """Decode two ASCII hex chars `[hi_ch, lo_ch]` -> `[byte (0..255) or -1 if invalid]`.

    Branchless combine on top of `parse_hex_nibble()`.
    """
    return seq(
        parse_hex_nibble(),  # [hi_ch, lo]
        swap(),
        parse_hex_nibble(),  # [lo, hi]
        dup2(),
        push_const(1), add(),
        swap(),
        push_const(1), add(),
        mul(),
        not_(), not_(),      # [lo, hi, valid (0 or 1)]
        roll(3, 1),          # [valid, lo, hi]
        push_const(16), mul(),
        add(),
        push_const(1), add(),
        mul(),
        push_const(1), sub(),
    )


# ---------------------------------------------------------------------------
# Base32 & Base64 encoding & decoding
# ---------------------------------------------------------------------------


def emit_base32_char() -> Widget:
    """Pop 5-bit value (0..31) and print RFC 4648 Base32 character."""
    return emit_from_alphabet(BASE32_ALPHABET)


def emit_base64_char() -> Widget:
    """Pop 6-bit value (0..63) and print RFC 4648 Base64 character."""
    return emit_from_alphabet(BASE64_ALPHABET)


def _emit_sextets(count: int, init_div: int) -> Widget:
    """Pop non-negative `v` and print `count` Base64 sextets MSB-first starting at divisor `init_div`."""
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
    return seq(push_const(init_div), push_const(count), repeat_loop(step), pop(), pop())


def emit_base64_triple() -> Widget:
    """Pop 3 bytes `[b0, b1, b2]` (`b2` on top) and print 4 RFC 4648 Base64 characters."""
    pack = seq(
        roll(3, 2), push_const(256), mul(),
        roll(3, 2), add(),
        push_const(256), mul(),
        add(),
    )
    return seq(pack, _emit_sextets(4, 262144))


def emit_base64_rem2() -> Widget:
    """Pop 2 trailing bytes `[b0, b1]` (`b1` on top) and print 3 Base64 chars + '='."""
    pack = seq(swap(), push_const(256), mul(), add(), push_const(4), mul())
    return seq(pack, _emit_sextets(3, 4096), emit_char("="))


def emit_base64_rem1() -> Widget:
    """Pop 1 trailing byte `[b0]` and print 2 Base64 chars + '=='."""
    return seq(push_const(16), mul(), _emit_sextets(2, 64), emit_str("=="))


def emit_base64_bytes(num_bytes: int) -> Widget:
    """Pop `num_bytes` bytes `[b0, ..., b_{n-1}]` (`b_{n-1}` on top) and print RFC 4648 Base64."""
    if num_bytes < 0:
        raise ValueError("num_bytes must be >= 0")
    if num_bytes == 0:
        return empty_widget()

    full_triples, rem = divmod(num_bytes, 3)
    parts: list[Widget] = [reverse_n(num_bytes)]  # b0 is now on top!
    if full_triples > 0:
        # Stack during loop: [..., b2, b1, b0, rem_count]
        triple_step = seq(roll(4, 1), reverse_n(3), emit_base64_triple())
        parts.extend([push_const(full_triples), repeat_loop(triple_step)])
    if rem == 2:
        parts.extend([swap(), emit_base64_rem2()])
    elif rem == 1:
        parts.append(emit_base64_rem1())
    return seq(*parts)


def decode_base64_char() -> Widget:
    """Branchless RFC 4648 Base64 char decoder: `[ch] -> [0..63, 64 for '=', or -1 invalid]`."""
    # Sum (val + 1) across 6 disjoint character classes, then subtract 1
    return seq(
        # Class 1: 'A'..'Z' -> (ch - 64)
        dup(), in_range(ord("A"), ord("Z")),
        pick(2), push_const(64), sub(), mul(),
        # Class 2: 'a'..'z' -> (ch - 70)
        pick(2), in_range(ord("a"), ord("z")),
        pick(3), push_const(70), sub(), mul(),
        add(),
        # Class 3: '0'..'9' -> (ch + 5)
        pick(2), in_range(ord("0"), ord("9")),
        pick(3), push_const(5), add(), mul(),
        add(),
        # Class 4: '+' (43) -> 63
        pick(2), push_const(ord("+")), eq(), push_const(63), mul(),
        add(),
        # Class 5: '/' (47) -> 64
        pick(2), push_const(ord("/")), eq(), push_const(64), mul(),
        add(),
        # Class 6: '=' (61) -> 65
        swap(), push_const(ord("=")), eq(), push_const(65), mul(),
        add(),
        push_const(1), sub(),
    )


def decode_base64_quad() -> Widget:
    """Decode 4 Base64 chars `[c0, c1, c2, c3]` -> `[b0, b1, b2, count]`.

    Fixed 4-item return arity (`count` in `{1, 2, 3}`, unused bytes `0`, or `[0, 0, 0, -1]`
    if invalid) so it composes cleanly inside `repeat_loop`.
    """
    # 1. Decode all 4 chars in a single loop -> [s0, s1, s2, s3]
    dec_step = seq(roll(5, 1), roll(4, -1), decode_base64_char(), roll(5, -1))
    decode_all = seq(push_const(4), repeat_loop(dec_step))

    # 2. Validate [s0(4), s1(3), s2(2), s3(1)]:
    #    s0 in 0..63, s1 in 0..63, s2 in 0..64, s3 in 0..64, and not (s2 == 64 and s3 != 64)
    validate = seq(
        pick(4), in_range(0, 63),
        pick(4), in_range(0, 63), mul(),
        pick(3), in_range(0, 64), mul(),
        pick(2), in_range(0, 64), mul(),
        # forbid (s2 == 64 and s3 != 64) -> multiply by not((s2==64) * (s3!=64))
        pick(3), push_const(64), eq(),
        pick(3), push_const(64), neq(),
        mul(), not_(),
        mul(),
    )

    valid_clean = seq(
        push_const(3),
        pick(3), push_const(64), eq(), sub(),
        pick(2), push_const(64), eq(), sub(),  # [s0, s1, s2, s3, count]
        roll(5, 1),                            # [count, s0, s1, s2, s3]
        push_const(64), mod(),
        swap(),
        push_const(64), mod(),
        swap(),                                # [count, s0, s1, s2', s3']
        roll(4, -1), push_const(64), mul(),
        roll(4, -1), add(), push_const(64), mul(),
        roll(3, -1), add(), push_const(64), mul(),
        add(),                                 # [count, v24]
        split_entropy(256),                    # [count, v16, b2]
        swap(),
        split_entropy(256),                    # [count, b2, b0, b1]
        roll(3, -1),                           # [count, b0, b1, b2]
        roll(4, -1),                           # [b0, b1, b2, count]
    )

    invalid_clean = seq(drop_n(4), push_const(0), push_const(0), push_const(0), push_const(-1))
    return seq(decode_all, validate, if_nonzero(valid_clean, invalid_clean))


# ---------------------------------------------------------------------------
# Base58 encoding (Bitcoin alphabet)
# ---------------------------------------------------------------------------


def emit_base58_u32() -> Widget:
    """Pop unsigned 32-bit integer `x` and print Bitcoin Base58 (0 -> '1')."""
    nonzero = seq(
        push_const(-1),      # sentinel beneath digits
        swap(),              # [-1, x]
        split_entropy(58),   # [-1, q (<2^27, npiet-safe!), d0]
        swap(),              # [-1, d0, q]
        while_loop(
            seq(dup(), push_const(0), greater()),
            seq(split_entropy(58), swap()),
        ),
        pop(),               # drop q=0 -> [-1, d0, ..., d_{k-1}]
        while_loop(
            seq(dup(), push_const(-1), neq()),
            emit_from_alphabet(BASE58_ALPHABET),
        ),
        pop(),               # drop sentinel -1
    )
    return seq(
        u32(),
        dup(),
        if_nonzero(nonzero, seq(pop(), emit_char("1"))),
    )


def emit_base58_bytes(num_bytes: int) -> Widget:
    """Pop `num_bytes` bytes `[b0, ..., b_{n-1}]` (`b_{n-1}` on top) and print Bitcoin Base58.

    Uses in-place base-256 -> base-58 long division (max intermediate 14,847, 100% npiet-safe)
    and constant-depth digit burial so digits emit MSB-first with zero reversal.
    """
    if num_bytes < 0:
        raise ValueError("num_bytes must be >= 0")
    if num_bytes == 0:
        return empty_widget()

    n = num_bytes

    # Phase 1: Count & emit leading '1's for leading 0x00 bytes without disturbing byte order.
    # Stack during loop: [b0..b_{n-1} (n), still_leading (1), rem (1)]
    # Each step:
    #   bury rem under (n+1) -> [rem, b0..b_{n-1}, still]
    #   pull b_i to top -> roll(n+1, -1) -> [rem, b1..b_{n-1}, still, b0]
    #   keep b0 while checking (still && b0 == 0):
    #     dup, not_ -> [..., still, b0, b0==0]
    #     pick(3), mul -> [..., still, b0, emit_one]
    #     dup -> if_nonzero(emit_char('1')) -> leaves new_still = emit_one!
    #     update still: roll(3, -1), pop -> [rem, b1..b_{n-1}, b0, new_still]
    #   pull rem back to top -> [b1..b_{n-1}, b0, new_still, rem]
    lead_step = seq(
        roll(n + 2, 1),      # [rem, b0..b_{n-1}, still]
        roll(n + 1, -1),     # [rem, b1..b_{n-1}, still, b0]
        dup(), not_(),       # [rem, b1..b_{n-1}, still, b0, b0==0]
        pick(3), mul(),      # [rem, b1..b_{n-1}, still, b0, new_still]
        dup(),
        if_nonzero(emit_char("1"), empty_widget()),
        roll(3, -1), pop(),  # drop old still -> [rem, b1..b_{n-1}, b0, new_still]
        roll(n + 2, -1),     # [b1..b_{n-1}, b0, new_still, rem]
    )
    leading_pass = seq(push_const(1), push_const(n), repeat_loop(lead_step))
    # Stack after leading_pass: [b0..b_{n-1}, all_zero (0 or 1)]

    # Phase 2: In-place base-256 -> base-58 long division (only when all_zero == 0).
    # Layout entering outer loop: [d_0..d_{k-1}, count=0, b0..b_{n-1}, keep_going=1]
    # Each outer pass divides b0..b_{n-1} by 58 in place:
    #   Inner loop state: [b0..b_{n-1} (n), carry (1), any_nz (1), rem (1)] (n+3 items)
    #   Step:
    #     bury rem under (n+2) -> [rem, b0..b_{n-1}, carry, any_nz]
    #     pull b_i (depth n+2) -> [rem, b1..b_{n-1}, carry, any_nz, b0]
    #     pull carry (depth 3) -> [rem, b1..b_{n-1}, any_nz, b0, carry]
    #     push 256, mul, add -> [rem, b1..b_{n-1}, any_nz, acc]
    #     split_entropy(58) -> [rem, b1..b_{n-1}, any_nz, q=b'_i, new_carry]
    #     update any_nz: pick(2), not_, not_, roll(4, -1), add, not_, not_ -> [rem, b1..b_{n-1}, q, new_carry, new_any_nz]
    #     pull rem back -> [b1..b_{n-1}, q, new_carry, new_any_nz, rem]
    div_byte_step = seq(
        roll(n + 3, 1),      # [rem, b0..b_{n-1}, carry, any_nz]
        roll(n + 2, -1),     # [rem, b1..b_{n-1}, carry, any_nz, b0]
        roll(3, -1),         # [rem, b1..b_{n-1}, any_nz, b0, carry]
        push_const(256), mul(),
        add(),               # [rem, b1..b_{n-1}, any_nz, acc]
        split_entropy(58),   # [rem, b1..b_{n-1}, any_nz, q, new_carry]
        pick(2), not_(), not_(),
        roll(4, -1),         # pull old any_nz -> [rem, b1..b_{n-1}, q, new_carry, q!=0, old_any_nz]
        add(), not_(), not_(),  # [rem, b1..b_{n-1}, q, new_carry, new_any_nz]
        roll(n + 3, -1),     # [b1..b_{n-1}, q, new_carry, new_any_nz, rem]
    )

    # Outer pass body (after cond pops keep_going=1):
    # Stack: [d_0..d_{k-1}, count, b0..b_{n-1}]
    # Run inner loop -> [d_0..d_{k-1}, count, b'0..b'_{n-1}, final_carry, any_nz]
    # Bury final_carry (digit d_k) below count:
    #   swap -> [..., count, b'0..b'_{n-1}, any_nz, d_k]
    #   roll(n + 3, 1) -> [..., d_k, count, b'0..b'_{n-1}, any_nz]
    #   increment count (at depth n+2):
    #     roll(n + 2, -1), push 1, add, roll(n + 2, 1) -> [..., d_k, count+1, b'0..b'_{n-1}, any_nz]
    div_pass = seq(
        push_const(0),       # carry = 0
        push_const(0),       # any_nz = 0
        push_const(n),
        repeat_loop(div_byte_step),  # [..., count, b'0..b'_{n-1}, d_k, any_nz]
        swap(),              # [..., count, b'0..b'_{n-1}, any_nz, d_k]
        roll(n + 3, 1),      # [..., d_k, count, b'0..b'_{n-1}, any_nz]
        roll(n + 2, -1),     # [..., d_k, b'0..b'_{n-1}, any_nz, count]
        push_const(1), add(),
        roll(n + 2, 1),      # [..., d_k, count+1, b'0..b'_{n-1}, any_nz]
    )

    convert_and_emit = seq(
        # Insert count = 0 below b0..b_{n-1}, push initial keep_going = 1
        push_const(0),
        roll(n + 1, 1),      # [count=0, b0..b_{n-1}]
        push_const(1),       # [count=0, b0..b_{n-1}, keep_going=1]
        while_loop(dup(), seq(pop(), div_pass)),
        pop(),               # drop keep_going=0 -> [d_0..d_{k-1}, count, 0*n]
        drop_n(n),           # [d_0..d_{k-1}, count] (MSB d_{k-1} is right below count!)
        repeat_loop(seq(swap(), emit_from_alphabet(BASE58_ALPHABET))),
    )

    return seq(
        leading_pass,
        if_nonzero(drop_n(n), convert_and_emit),
    )
