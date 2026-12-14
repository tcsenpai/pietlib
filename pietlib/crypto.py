"""Cryptographic primitives, checksums, ciphers, and SHA-256 for Piet."""

from __future__ import annotations

import math

from .aes import (
    aes128_decrypt_block,
    aes128_emit_block,
    aes128_encrypt_block,
    aes_inv_sbox,
    aes_sbox,
    aes_xtime,
)
from .bits import and_bits, mask_bits, not_bits, rotr_bits, shl, shr_u32, u32, xor_bits, xor_low_byte
from .core import Widget, empty_widget, seq, wrap_widgets
from .encoding import emit_hex_u32
from .entropy import split_entropy
from .flow import if_nonzero, repeat_loop, while_loop
from .stack import (
    add,
    div,
    drop_n,
    dup,
    greater,
    mod,
    mul,
    over,
    pick,
    pop,
    push_const,
    roll,
    sub,
    swap,
)


def _first_n_primes(n: int) -> list[int]:
    primes: list[int] = []
    cand = 2
    while len(primes) < n:
        if all(cand % p != 0 for p in primes if p * p <= cand):
            primes.append(cand)
        cand += 1
    return primes


def _icbrt(n: int) -> int:
    if n <= 0:
        return 0
    x = int(round(n ** (1.0 / 3.0)))
    while (x + 1) ** 3 <= n:
        x += 1
    while x ** 3 > n:
        x -= 1
    return x


def _sha256_init_words() -> list[int]:
    """First 32 bits of fractional parts of square roots of the first 8 primes."""
    return [math.isqrt(p << 64) - (math.isqrt(p) << 32) for p in _first_n_primes(8)]


def _sha256_round_constants() -> list[int]:
    """First 32 bits of fractional parts of cube roots of the first 64 primes."""
    return [_icbrt(p << 96) - (_icbrt(p) << 32) for p in _first_n_primes(64)]


# ---------------------------------------------------------------------------
# Modular arithmetic (RSA / Diffie-Hellman)
# ---------------------------------------------------------------------------


def mod_pow() -> Widget:
    """Modular exponentiation via binary square-and-multiply: [base, exp, mod] -> [base^exp % mod].

    Safe for any modulus < 2^31 (intermediate products fit in signed 64-bit integers).
    """
    setup = seq(
        roll(3, 1),          # [m, base, exp]
        swap(),              # [m, exp, base]
        pick(3),             # [m, exp, base, m]
        mod(),               # [m, exp, base % m]
        swap(),              # [m, base', exp]
        push_const(1),
        pick(4),             # [m, base', exp, 1, m]
        mod(),               # [m, base', exp, 1 % m]
    )

    cond = seq(over(), push_const(0), greater())

    mul_acc = seq(
        pick(3),             # [m, base, exp, acc, base]
        mul(),               # [m, base, exp, acc*base]
        pick(4),             # [m, base, exp, acc*base, m]
        mod(),               # [m, base, exp, acc']
    )

    body = seq(
        over(),
        push_const(2),
        mod(),
        if_nonzero(mul_acc, empty_widget()),
        # base = (base * base) % m
        roll(3, 2),          # [m, exp, acc, base]
        dup(),
        mul(),
        pick(4),             # [m, exp, acc, base*base, m]
        mod(),               # [m, exp, acc, base']
        roll(3, 1),          # [m, base', exp, acc]
        # exp = exp // 2
        swap(),
        push_const(2),
        div(),
        swap(),              # [m, base', exp', acc]
    )

    cleanup = seq(
        roll(4, 1),          # [acc, m, base, 0]
        pop(),
        pop(),
        pop(),               # [acc]
    )

    return seq(setup, while_loop(cond, body), cleanup)


# ---------------------------------------------------------------------------
# Checksums and non-cryptographic hashes
# ---------------------------------------------------------------------------


def adler32_init() -> Widget:
    """Push initial Adler-32 state [a=1, b=0]."""
    return seq(push_const(1), push_const(0))


def adler32_step() -> Widget:
    """Update Adler-32 state with one byte: [a, b, byte] -> [a', b']."""
    # [a, b, byte] -> roll(3, 2) -> [b, byte, a] -> add -> [b, a+byte]
    # -> push 65521, mod -> [b, a'] -> dup -> [b, a', a']
    # -> roll(3, 2) -> [a', a', b] -> add -> push 65521, mod -> [a', b']
    return seq(
        roll(3, 2),
        add(),
        push_const(65521),
        mod(),
        dup(),
        roll(3, 2),
        add(),
        push_const(65521),
        mod(),
    )


def adler32_finish() -> Widget:
    """Finalize Adler-32 state: [a, b] -> [(b << 16) + a]."""
    return seq(push_const(65536), mul(), add())


def djb2_init() -> Widget:
    """Push initial DJB2 32-bit state [5381]."""
    return push_const(5381)


def djb2_step() -> Widget:
    """Update DJB2 hash with one byte: [h, byte] -> [(h * 33 + byte) mod 2^32]."""
    return seq(swap(), push_const(33), mul(), add(), mask_bits(32))


def fnv1a_32_init() -> Widget:
    """Push initial FNV-1a 32-bit offset basis [2166136261]."""
    return push_const(2166136261)


def fnv1a_32_step() -> Widget:
    """Update FNV-1a 32-bit hash with one byte: [h, byte] -> [((h ^ byte) * 16777619) mod 2^32]."""
    return seq(xor_low_byte(), push_const(16777619), mul(), mask_bits(32))


def crc32_init() -> Widget:
    """Push initial IEEE 802.3 CRC-32 state [0xFFFFFFFF]."""
    return push_const(0xFFFFFFFF)


def crc32_step() -> Widget:
    """Update IEEE 802.3 CRC-32 state with one byte: [crc, byte] -> [crc']."""
    bit_step = seq(
        swap(),              # [rem, crc]
        u32(),               # ensure unsigned before >> 1
        split_entropy(2),    # [rem, crc >> 1, lsb]
        if_nonzero(
            seq(push_const(0xEDB88320), xor_bits(32)),
            empty_widget(),
        ),
        swap(),              # [crc', rem]
    )
    return seq(xor_low_byte(), push_const(8), repeat_loop(bit_step))


def crc32_finish() -> Widget:
    """Finalize IEEE 802.3 CRC-32 state: [crc] -> [~crc mod 2^32]."""
    return not_bits(32)


# ---------------------------------------------------------------------------
# Classic ciphers and One-Time Pad primitive
# ---------------------------------------------------------------------------


def xor_byte() -> Widget:
    """One-Time Pad / XOR stream primitive: [plain_byte, key_byte] -> [plain_byte ^ key_byte]."""
    return xor_bits(8)


def caesar_lower(shift: int) -> Widget:
    """Shift lowercase ASCII letter 'a'..'z' by `shift`: [ch] -> [shifted_ch]."""
    s = shift % 26
    return seq(push_const(97), sub(), push_const(s), add(), push_const(26), mod(), push_const(97), add())


def luhn_check_digit() -> Widget:
    """Convert accumulated Luhn digit sum to check digit: [sum] -> [(10 - (sum % 10)) % 10]."""
    return seq(push_const(10), mod(), push_const(10), swap(), sub(), push_const(10), mod())


def xorshift32() -> Widget:
    """Marsaglia xorshift32 PRNG step (non-zero 32-bit state): [s] -> [s'].

    Deterministic PRNG for games, procedural art, or tests (not cryptographic).
    Safe on stock npiet via u32() normalization.
    """
    return seq(
        u32(),
        dup(), shl(13), mask_bits(32), xor_bits(32),
        dup(), shr_u32(17), xor_bits(32),
        dup(), shl(5), mask_bits(32), xor_bits(32),
    )


# ---------------------------------------------------------------------------
# FIPS 180-4 SHA-256 (multi-block compression + single-block + HMAC-SHA256)
# ---------------------------------------------------------------------------


def _sha256_sigma0_small() -> Widget:
    """s0(x) = ROTR(x, 7) ^ ROTR(x, 18) ^ SHR(x, 3): [x] -> [s0(x)]."""
    return seq(
        u32(),
        dup(), rotr_bits(32, 7),
        over(), rotr_bits(32, 18),
        xor_bits(32),
        swap(), shr_u32(3),
        xor_bits(32),
    )


def _sha256_sigma1_small() -> Widget:
    """s1(x) = ROTR(x, 17) ^ ROTR(x, 19) ^ SHR(x, 10): [x] -> [s1(x)]."""
    return seq(
        u32(),
        dup(), rotr_bits(32, 17),
        over(), rotr_bits(32, 19),
        xor_bits(32),
        swap(), shr_u32(10),
        xor_bits(32),
    )


def _sha256_sigma0_big() -> Widget:
    """Sigma0(x) = ROTR(x, 2) ^ ROTR(x, 13) ^ ROTR(x, 22): [x] -> [Sigma0(x)]."""
    return seq(
        u32(),
        dup(), rotr_bits(32, 2),
        over(), rotr_bits(32, 13),
        xor_bits(32),
        swap(), rotr_bits(32, 22),
        xor_bits(32),
    )


def _sha256_sigma1_big() -> Widget:
    """Sigma1(x) = ROTR(x, 6) ^ ROTR(x, 11) ^ ROTR(x, 25): [x] -> [Sigma1(x)]."""
    return seq(
        u32(),
        dup(), rotr_bits(32, 6),
        over(), rotr_bits(32, 11),
        xor_bits(32),
        swap(), rotr_bits(32, 25),
        xor_bits(32),
    )


def sha256_pad_blocks(data: bytes) -> list[list[int]]:
    """Host-side FIPS 180-4 multi-block padding helper for arbitrary-length messages.

    Returns a list of 64-byte blocks, each as 16 big-endian 32-bit unsigned integers.
    """
    bit_len = len(data) * 8
    padded = bytearray(data)
    padded.append(0x80)
    while (len(padded) % 64) != 56:
        padded.append(0)
    padded.extend(bit_len.to_bytes(8, "big"))
    blocks: list[list[int]] = []
    for off in range(0, len(padded), 64):
        chunk = padded[off : off + 64]
        blocks.append([int.from_bytes(chunk[i : i + 4], "big") for i in range(0, 64, 4)])
    return blocks


def sha256_pad_bytes(data: bytes) -> list[int]:
    """Host-side FIPS 180-4 single-block padding helper (for len(data) <= 55 bytes).

    Returns 16 big-endian 32-bit integers ready to push or stream into `sha256_block()`.
    """
    if len(data) > 55:
        raise ValueError("Single-block helper supports up to 55 bytes; use sha256_pad_blocks()")
    return sha256_pad_blocks(data)[0]


def sha256_init() -> Widget:
    """Push initial FIPS 180-4 SHA-256 chaining state [H0, ..., H7]."""
    return seq(*[push_const(v) for v in _sha256_init_words()])


def sha256_compress() -> Widget:
    """FIPS 180-4 SHA-256 compression function for one 512-bit block.

    Stack input (bottom -> top): chaining state [H0..H7 (8)], message block [W0..W15 (16)].
    Stack output (bottom -> top): updated chaining state [H0'..H7' (8)].
    """
    from .text import lookup_table

    k_consts = _sha256_round_constants()

    # Clone incoming H0..H7 (at depth 24..17 beneath W0..W15) into working state a..h on top!
    # Picking depth 24 eight times in a row copies H0, H1, ..., H7 in order!
    setup = seq(
        *[pick(24) for _ in range(8)],  # [H0..H7 (8), W0..W15 (16), a..h (8)]
        push_const(0),                  # t = 0
    )

    # Loop condition: t < 64 (i.e. 64 > t)
    cond = seq(dup(), push_const(64), swap(), greater())

    # Step 1: Obtain W_t and advance 16-word W ring (at depths 25..10 from top [a..h, t])
    w_lt_16 = seq(
        roll(25, 24),        # pull W_0 to top -> [W_1..W_15, a..h, t, W_0]
        dup(),               # [W_1..W_15, a..h, t, W_0, W_0]
        roll(11, 1),         # bury W_0 into W_15 slot -> [W_1..W_15, W_0, a..h, t, W_0]
    )

    w_ge_16 = seq(
        pick(25),            # W[t-16]
        pick(25),            # W[t-15] (24+1)
        _sha256_sigma0_small(),
        add(),
        pick(17),            # W[t-7] (16+1)
        add(),
        pick(12),            # W[t-2] (11+1)
        _sha256_sigma1_small(),
        add(),
        mask_bits(32),       # new_W on top (shift +1)
        roll(26, 25),        # pull old W[t-16] to top
        pop(),               # drop old W[t-16]
        dup(),
        roll(11, 1),         # bury new_W into W_15 slot; leave new_W on top
    )

    get_w_t = seq(
        dup(),
        push_const(16),
        swap(),
        greater(),           # 16 > t
        if_nonzero(w_lt_16, w_ge_16),
    )

    # Step 2: temp1 = (W_t + K[t] + h + Sigma1(e) + Ch(e, f, g)) mod 2^32
    # Depths with W_t at 1: t=2, h=3, g=4, f=5, e=6, d=7, c=8, b=9, a=10
    compute_temp1 = seq(
        pick(2),             # t
        lookup_table(k_consts),
        add(),               # W_t + K[t]
        pick(3),             # h
        add(),
        pick(6),             # e
        _sha256_sigma1_big(),
        add(),
        # Ch(e, f, g) = (e & f) + ((~e) & g)  (disjoint bits -> add == xor!)
        pick(6),             # e
        pick(6),             # f (5+1)
        and_bits(32),        # [..., sum, e&f]
        pick(7),             # e (6+1)
        not_bits(32),
        pick(6),             # g (4+2)
        and_bits(32),        # [..., sum, e&f, (~e)&g]
        add(),               # Ch
        add(),
        mask_bits(32),       # temp1 at depth 1
    )

    # Step 3: temp2 = (Sigma0(a) + Maj(a, b, c)) mod 2^32
    # Depths with temp1 at 1: t=2, h=3, g=4, f=5, e=6, d=7, c=8, b=9, a=10
    compute_temp2 = seq(
        pick(10),            # a
        _sha256_sigma0_big(),# [..., temp1, S0] (a=11, b=10, c=9)
        pick(11),            # a
        pick(11),            # b (10+1)
        and_bits(32),        # [..., temp1, S0, a&b] (a=12, b=11, c=10)
        pick(12),            # a
        pick(11),            # c (10+1)
        and_bits(32),
        xor_bits(32),        # [..., temp1, S0, (a&b)^(a&c)]
        pick(11),            # b
        pick(11),            # c (10+1)
        and_bits(32),
        xor_bits(32),        # [..., temp1, S0, Maj]
        add(),
        mask_bits(32),       # [..., temp1, temp2]
    )

    # Step 4: Update [a, b, c, d, e, f, g, h, t, temp1, temp2] -> [new_a, a, b, c, new_e, e, f, g, t+1]
    update_state = seq(
        over(),              # [..., t, temp1, temp2, temp1]
        add(),
        mask_bits(32),       # [..., d, e, f, g, h, t, temp1, new_a]
        pick(8),             # d
        roll(3, 2),          # pull temp1 to top -> [..., t, new_a, d, temp1]
        add(),
        mask_bits(32),       # [a, b, c, d, e, f, g, h, t, new_a, new_e]
        roll(4, 3), pop(),   # drop h -> [a, b, c, d, e, f, g, t, new_a, new_e]
        roll(7, 6), pop(),   # drop d -> [a, b, c, e, f, g, t, new_a, new_e]
        roll(6, 1),          # bury new_e before e -> [a, b, c, new_e, e, f, g, t, new_a]
        roll(9, 1),          # bury new_a before a -> [new_a, a, b, c, new_e, e, f, g, t]
        push_const(1),
        add(),               # t + 1
    )

    round_body = wrap_widgets(
        [get_w_t, compute_temp1, compute_temp2, update_state],
        max_row_width=140,
    )

    # Finalize:
    # Stack after loop: [H0..H7 (8), W_ring (16), a..h (8), 64]
    # Pop t=64, pull W_ring(16) above a..h and pop all 16 words -> [H0..H7, a..h]
    # Then for each of the 8 words (from H7+h down to H0+a), add mod 2^32 and rotate into place:
    add_one_word = seq(
        # Stack: [H_rem..., a_rem..., H_top?]. Let's keep [H0..H7, a..h]:
        # Pull H0 (depth 16) to top, pull a (depth 9 -> now 9) to top, add mod 2^32, bury to depth 15!
        # Verify on 2 pairs [H0, H1, a, b] (depth 4 -> 3 -> 2):
        #   iter 0: roll(16, 15) -> [H1..H7, a..h, H0]; roll(9, 8) -> [H1..H7, b..h, H0, a];
        #           add, mask32 -> [H1..H7, b..h, H0']; roll(15, 1) -> [H0', H1..H7, b..h]!
        #   Wait: depth shrinks by 1 each iteration! Better: ALWAYS use fixed depth 16!
        #   Start [H0..H7, a..h]:
        #     iter 0: roll(16, 15) -> [H1..H7, a..h, H0]
        #             roll(9, 8)   -> [H1..H7, b..h, H0, a]
        #             add, mask32  -> [H1..H7, b..h, H0']
        #             roll(15, 1)  -> [H0', H1..H7, b..h]  (15 items)
        #   If we unroll i = 0..7 with exact depth d = 16 - i, it's only 8 tiny steps!
    )
    _ = add_one_word  # unused placeholder replaced by exact loop below

    combine_ops: list[Widget] = [pop(), roll(24, 8)] + [pop()] * 16
    # Stack is now [H0, H1, H2, H3, H4, H5, H6, H7, a, b, c, d, e, f, g, h] (16 items)
    # Pair i (0..7): H_i is at depth (16 - i), state_i is at depth (8 - i) before pulling H_i
    # (so after pulling H_i to top, state_i is at depth (9 - i)!).
    # Bury result H_i' to depth (15 - i)? Wait: if we bury to depth (15 - i):
    #   i=0: [H0, H1..H7, a, b..h] (16) -> pull H0 (16), pull a (9) -> add -> [H1..H7, b..h, H0'] (15)
    #        -> bury H0' to depth 15 -> [H0', H1..H7, b..h]!
    #   Wait: then for i=1, H1 is at depth 14 (NOT 15!), and b is at depth 7!
    #   Let's verify:
    #     Before i: [H0'..H_{i-1}', H_i..H7 (8-i), state_i..h (8-i)] -> total = 16 - i items!
    #     H_i is at depth 2*(8 - i) = 16 - 2*i!
    #     Pull H_i: roll(16 - 2*i, 15 - 2*i) -> [H0'..H_{i-1}', H_{i+1}..H7 (7-i), state_i..h (8-i), H_i]
    #     Now state_i is at depth (8 - i) + 1 = 9 - i!
    #     Pull state_i: roll(9 - i, 8 - i) -> [..., H_i, state_i]
    #     add, mask_bits(32) -> [H0'..H_{i-1}', H_{i+1}..H7 (7-i), state_{i+1}..h (7-i), H_i']
    #     Bury H_i' right after H0'..H_{i-1}', i.e., at depth 2*(7 - i) + 1 = 15 - 2*i!
    #     Verify i=7: depth of H7 = 2, pull H7 (roll(2,1)) -> [..., h, H7], pull h (roll(2,1)) -> [..., H7, h],
    #     add, mask32 -> [H0'..H6', H7']! (bury depth = 1 -> no-op!).
    #   EXACT FOR ALL i = 0..7!
    for i in range(8):
        d_h = 16 - 2 * i
        d_s = 9 - i
        d_bury = 15 - 2 * i
        combine_ops.extend(
            [
                roll(d_h, d_h - 1),
                roll(d_s, d_s - 1),
                add(),
                mask_bits(32),
            ]
        )
        if d_bury > 1:
            combine_ops.append(roll(d_bury, 1))

    return seq(setup, while_loop(cond, round_body), seq(*combine_ops))


def sha256_block() -> Widget:
    """FIPS 180-4 SHA-256 for a single padded 512-bit block: [W0..W15] -> [H0..H7]."""
    return seq(sha256_init(), roll(24, 8), sha256_compress())


def sha256_blocks() -> Widget:
    """Multi-block SHA-256 sharing a single `sha256_compress()` inside a loop.

    Stack input (bottom -> top): blocks in reverse order `[block_k(16), ..., block_1(16), num_blocks]`.
    Stack output (bottom -> top): final digest `[H0..H7 (8)]`.
    """
    # Move num_blocks above H_init: [block_k..block_1, k] -> [block_k..block_1, H0..H7, k]
    setup = seq(sha256_init(), roll(9, -1))
    # Inside repeat_loop: [..., next_block(16), H0..H7(8), rem]
    # Bury rem below 24 items -> [..., rem, next_block(16), H0..H7(8)]
    # Bury H0..H7 below next_block -> [..., rem, H0..H7(8), next_block(16)]
    # Compress -> [..., rem, H0'..H7'(8)] -> pull rem to top -> [..., H0'..H7'(8), rem]
    step = seq(
        roll(25, 1),
        roll(24, 8),
        sha256_compress(),
        roll(9, -1),
    )
    return seq(setup, repeat_loop(step))


def hmac_sha256_prepare(key: bytes, msg: bytes) -> tuple[list[int], list[list[int]]]:
    """Host-side RFC 2104 key normalization + inner-message block padding for `hmac_sha256()`.

    Returns `(key_words_16, msg_blocks)` where `key_words_16` is the 64-byte normalized key
    (hashed if >64 bytes, zero-padded to 64 bytes) as 16 big-endian u32 words, and
    `msg_blocks` are the padded blocks for `ipad_block || msg` (starting from block 1, i.e., `msg`
    padded with total bit length `(64 + len(msg)) * 8`).
    """
    import hashlib

    if len(key) > 64:
        key = hashlib.sha256(key).digest()
    k64 = key.ljust(64, b"\x00")
    k_words = [int.from_bytes(k64[i : i + 4], "big") for i in range(0, 64, 4)]

    # Pad msg with bit length of (64 + len(msg)) bytes
    total_bits = (64 + len(msg)) * 8
    padded = bytearray(msg)
    padded.append(0x80)
    while (len(padded) % 64) != 56:
        padded.append(0)
    padded.extend(total_bits.to_bytes(8, "big"))
    msg_blocks = [
        [int.from_bytes(padded[off + i : off + i + 4], "big") for i in range(0, 64, 4)]
        for off in range(0, len(padded), 64)
    ]
    return k_words, msg_blocks


def _xor_16_words_const(const_u32: int) -> Widget:
    """XOR top 16 u32 words with constant `const_u32` in a single loop."""
    step = seq(
        roll(17, 1),         # [rem, w0..w15]
        roll(16, -1),        # [rem, w1..w15, w0]
        push_const(const_u32),
        xor_bits(32),        # [rem, w1..w15, w0^c]
        roll(17, -1),        # [w1..w15, w0^c, rem]
    )
    return seq(push_const(16), repeat_loop(step))


def hmac_sha256() -> Widget:
    """RFC 2104 HMAC-SHA256 for single-block inner message (<=55B) using ONE `sha256_compress()`.

    Stack input (bottom -> top): 16 normalized key words `[K0..K15]`, then 16 padded message
    words `[M0..M15]` (from `hmac_sha256_prepare(key, msg)`).
    Stack output (bottom -> top): 8 big-endian u32 MAC words `[H0..H7]`.
    """
    # Build 2-pass loop around a single sha256_blocks() call!
    # Pass 0 (inner): inputs [M(16), ipad_K(16)] -> digest inner_H(8)
    # Pass 1 (outer): inputs [pad(inner_H)(16), opad_K(16)] -> final MAC(8)
    # To avoid cloning sha256_compress(), run a single loop (pass = 0, 1) around sha256_blocks():
    #   Before loop:
    #     [K(16), M(16)] -> duplicate K beneath M -> [K(16), M(16), K(16)]
    #     XOR top K with 0x36363636 -> [K(16), M(16), ipad_K(16)]
    #     push pass = 0 -> [K(16), M(16), ipad_K(16), pass=0]
    #   Wait: inside loop (`while pass < 2`):
    #     1. Bury pass below 32 items: roll(33, 1) -> [K_or_empty..., pass, block2(16), block1(16)]
    #     2. push 2, sha256_blocks() -> [..., pass, H(8)]
    #     3. Pull pass to top: roll(9, -1) -> [..., H(8), pass]
    #     4. If pass == 0 (i.e. not(pass)):
    #          transform [K(16), H(8)] into [pad(H)(16), opad_K(16)]!
    #          - pad H(8) to 16 words: push 0x80000000, 0*6, 768 -> [K(16), pad_H(16)]
    #          - roll K(16) to top: roll(32, 16) -> [pad_H(16), K(16)]
    #          - _xor_16_words_const(0x5c5c5c5c) -> [pad_H(16), opad_K(16)]
    #     5. Increment pass (+1)!
    #   After loop: pop pass (2) -> leaves [final MAC H0..H7 (8)]!
    #   CHECK: ONLY ONE COPY OF `sha256_compress()` IN THE ENTIRE IMAGE!!
    dup_k = seq(*[pick(32) for _ in range(16)])  # [K(16), M(16), K(16)]
    setup = seq(
        dup_k,
        _xor_16_words_const(0x36363636),         # [K(16), M(16), ipad_K(16)]
        push_const(0),                           # pass = 0
    )

    prep_outer = seq(
        # Stack: [K(16), inner_H(8), pass=0] -> bury pass, build [pad_H(16), opad_K(16)], restore pass
        roll(25, 1),                             # [pass=0, K(16), inner_H(8)]
        push_const(0x80000000),
        push_const(0), push_const(0), push_const(0),
        push_const(0), push_const(0), push_const(0),
        push_const(768),                         # (64 + 32) * 8 = 768 bits
        roll(32, 16),                            # [pass=0, pad_H(16), K(16)]
        _xor_16_words_const(0x5C5C5C5C),         # [pass=0, pad_H(16), opad_K(16)]
        roll(33, -1),                            # [pad_H(16), opad_K(16), pass=0]
    )

    cond = seq(dup(), push_const(2), swap(), greater())
    body = seq(
        roll(33, 1),                             # [..., pass, block2(16), block1(16)]
        push_const(2),
        sha256_blocks(),                         # [..., pass, H(8)]
        roll(9, -1),                             # [..., H(8), pass]
        dup(),
        if_nonzero(empty_widget(), prep_outer),
        push_const(1),
        add(),
    )

    return seq(setup, while_loop(cond, body), pop())


def sha256_emit_digest() -> Widget:
    """Pop 8 digest words [H0, H1, ..., H7] (H7 on top) and print 64-char lowercase hex digest."""
    # Print H0 first (depth 8), then H1 (depth 7), ..., H7 (depth 1)
    parts: list[Widget] = []
    for rem in range(8, 0, -1):
        if rem > 1:
            parts.append(roll(rem, rem - 1))
        parts.append(emit_hex_u32())
    return seq(*parts)
