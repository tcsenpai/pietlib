"""FIPS 197 AES-128 block encryption for Piet (full 10 rounds + on-the-fly key schedule)."""

from __future__ import annotations

from .bits import xor_bits
from .core import Widget, empty_widget, seq, wrap_widgets
from .encoding import emit_hex_byte
from .flow import if_nonzero, repeat_loop, while_loop
from .stack import add, drop_n, dup, greater, pick, pop, push_const, roll, sub, swap
from .text import lookup_table


def _gf256_mul_host(a: int, b: int) -> int:
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1B
        b >>= 1
    return p


def _gf256_inv_host(a: int) -> int:
    if a == 0:
        return 0
    # a^254 in GF(2^8)
    r = 1
    base = a
    exp = 254
    while exp:
        if exp & 1:
            r = _gf256_mul_host(r, base)
        base = _gf256_mul_host(base, base)
        exp >>= 1
    return r


def _aes_sbox_table() -> list[int]:
    """Compute the 256-byte FIPS 197 S-box algebraically over GF(2^8)."""
    sbox: list[int] = []
    for x in range(256):
        inv = _gf256_inv_host(x)
        # Affine transform over GF(2)
        rot = inv
        acc = inv
        for _ in range(4):
            rot = ((rot << 1) | (rot >> 7)) & 0xFF
            acc ^= rot
        sbox.append(acc ^ 0x63)
    return sbox


def aes_xtime() -> Widget:
    """GF(2^8) multiply by 0x02 modulo x^8+x^4+x^3+x+1 (0x11B): [b] -> [xtime(b)]."""
    reduce_w = seq(push_const(256), sub(), push_const(0x1B), xor_bits(8))
    return seq(
        dup(),
        add(),               # 2 * b
        dup(),
        push_const(255),
        greater(),           # (2*b) > 255
        if_nonzero(reduce_w, empty_widget()),
    )


def aes_sbox() -> Widget:
    """FIPS 197 SubBytes lookup: [byte] -> [SBOX[byte]]."""
    return lookup_table(_aes_sbox_table())


def _aes_shift_rows() -> Widget:
    """ShiftRows on top 16 column-major state bytes [s0..s15]."""
    perm = [0, 5, 10, 15, 4, 9, 14, 3, 8, 13, 2, 7, 12, 1, 6, 11]
    parts: list[Widget] = []
    for i, src in enumerate(perm):
        # Depth of s[src] before pushing new[i] is (16 - src + i)
        parts.append(pick(16 - src + i))
    parts.append(roll(32, 16))
    parts.extend([pop()] * 16)
    return seq(*parts)


def _aes_mix_one_column() -> Widget:
    """MixColumns on top 4 bytes [a0, a1, a2, a3] -> [b0, b1, b2, b3].

    Uses t = a0^a1^a2^a3 and b_i = a_i ^ t ^ xtime(a_i ^ a_{(i+1)%4}).
    """
    # Stack: [a0, a1, a2, a3] (a3=1, a2=2, a1=3, a0=4)
    # Compute t = a0^a1^a2^a3 -> [a0, a1, a2, a3, t] (t=1, a3=2, a2=3, a1=4, a0=5)
    calc_t = seq(
        pick(4), pick(4), xor_bits(8),
        pick(3), xor_bits(8),
        pick(2), xor_bits(8),
    )

    # b0 = a0 ^ t ^ xtime(a0 ^ a1)  [a0=5, a1=4, t=1]
    b0 = seq(
        pick(5), pick(5), xor_bits(8), aes_xtime(),  # xtime(a0^a1)
        pick(6), xor_bits(8),                        # ^ a0
        pick(2), xor_bits(8),                        # ^ t
    )
    # Now [a0, a1, a2, a3, t, b0] (shift +1: a0=6, a1=5, a2=4, a3=3, t=2)
    b1 = seq(
        pick(5), pick(5), xor_bits(8), aes_xtime(),  # xtime(a1^a2)
        pick(6), xor_bits(8),                        # ^ a1
        pick(3), xor_bits(8),                        # ^ t
    )
    # Now [a0, a1, a2, a3, t, b0, b1] (shift +2: a0=7, a1=6, a2=5, a3=4, t=3)
    b2 = seq(
        pick(5), pick(5), xor_bits(8), aes_xtime(),  # xtime(a2^a3)
        pick(6), xor_bits(8),                        # ^ a2
        pick(4), xor_bits(8),                        # ^ t
    )
    # Now [a0, a1, a2, a3, t, b0, b1, b2] (shift +3: a0=8, a1=7, a2=6, a3=5, t=4)
    b3 = seq(
        pick(5), pick(9), xor_bits(8), aes_xtime(),  # xtime(a3^a0)
        pick(6), xor_bits(8),                        # ^ a3
        pick(5), xor_bits(8),                        # ^ t
    )
    # Now [a0, a1, a2, a3, t, b0, b1, b2, b3] (9 items) -> drop [a0..a3, t]
    cleanup = seq(roll(9, 4), pop(), pop(), pop(), pop(), pop())
    return wrap_widgets([calc_t, b0, b1, b2, b3, cleanup], max_row_width=120)


def _aes_mix_columns() -> Widget:
    """Apply MixColumns across all 4 columns of top 16 bytes [s0..s15] using a single loop."""
    # Stack during loop: [s0..s15 (16), rem (1)]
    # Each iteration:
    #   bury rem to depth 17 -> [rem, s0..s15]
    #   mix top 4 bytes (col 3) -> [rem, s0..s11, b12..b15]
    #   rotate 16 bytes by 4 -> [rem, b12..b15, s0..s11] (next col on top!)
    #   pull rem back to top -> [b12..b15, s0..s11, rem]
    # After 4 iterations, all 4 columns have been mixed and rotated full circle back into [b0..b15]!
    step = seq(
        roll(17, 1),
        _aes_mix_one_column(),
        roll(16, 4),
        roll(17, 16),
    )
    return seq(push_const(4), repeat_loop(step))


def _aes_sub_bytes() -> Widget:
    """Apply S-box to top 16 bytes [s0..s15] using a single loop and one S-box table."""
    # Stack during loop: [s0..s15 (16), new_0..new_{i-1} (i), rem (1)]
    # Depth of s_i is ALWAYS 17!
    step = seq(
        pick(17),
        aes_sbox(),
        swap(),
    )
    return seq(
        push_const(16),
        repeat_loop(step),   # [old(16), new(16)]
        roll(32, 16),
        *[pop()] * 16,
    )


def _aes_add_round_key() -> Widget:
    """XOR top 16 state bytes with 16 round-key bytes below rcon:
    [K0..K15 (16), rcon (1), S0..S15 (16)] -> [K0..K15 (16), rcon (1), S'0..S'15 (16)].
    """
    # Stack during loop: [K(16), rcon(1), S(16), S'0..S'_{i-1}(i), rem(1)]
    # Constant depths: K_i at 34, S_i at 17 (18 after picking K_i).
    step = seq(
        pick(34),
        pick(18),
        xor_bits(8),
        swap(),
    )
    return seq(
        push_const(16),
        repeat_loop(step),   # [K(16), rcon(1), old_S(16), new_S(16)]
        roll(32, 16),
        *[pop()] * 16,
    )


def _aes_next_round_key() -> Widget:
    """Advance AES-128 round key on-the-fly: [K0..K15 (16), rcon (1)] -> [K'0..K'15 (16), xtime(rcon)]."""
    # First 4 bytes: K'0 = K0 ^ SBOX[K13] ^ rcon; K'1 = K1 ^ SBOX[K14]; K'2 = K2 ^ SBOX[K15]; K'3 = K3 ^ SBOX[K12]
    # Depths at start [K0..K15, rcon]: rcon=1, K15=2, K14=3, K13=4, K12=5, K0=17, K1=16, K2=15, K3=14
    col0 = wrap_widgets(
        [
            # K'0 = K0 ^ SBOX[K13] ^ rcon
            pick(17),        # K0 (shift +1)
            pick(5),         # K13 (4+1)
            aes_sbox(),
            xor_bits(8),
            pick(2),         # rcon (1+1)
            xor_bits(8),     # [K0..K15, rcon, K'0] (shift +1)
            # K'1 = K1 ^ SBOX[K14]
            pick(17),        # K1 (16+1)
            pick(5),         # K14 (3+2)
            aes_sbox(),
            xor_bits(8),     # [..., K'0, K'1] (shift +2)
            # K'2 = K2 ^ SBOX[K15]
            pick(17),        # K2 (15+2)
            pick(5),         # K15 (2+3)
            aes_sbox(),
            xor_bits(8),     # [..., K'0, K'1, K'2] (shift +3)
            # K'3 = K3 ^ SBOX[K12]
            pick(17),        # K3 (14+3)
            pick(9),         # K12 (5+4)
            aes_sbox(),
            xor_bits(8),     # [K0..K15, rcon, K'0, K'1, K'2, K'3]
        ],
        max_row_width=140,
    )

    # Remaining 12 bytes j=4..15: K'_j = K_j ^ K'_{j-4}
    # With rem on top: [K0..K15, rcon, K'0..K'_{j-1}, rem] -> K_j is ALWAYS at depth 18, K'_{j-4} at depth 5 (6 after pick(18))
    rest_step = seq(
        pick(18),
        pick(6),
        xor_bits(8),
        swap(),
    )

    # After repeat_loop(12): [K0..K15 (16), rcon (1), K'0..K'15 (16)]
    # Pull rcon (depth 17) to top, advance rcon = xtime(rcon), drop old K0..K15!
    finish = seq(
        roll(17, 16),        # [K0..K15 (16), K'0..K'15 (16), rcon]
        aes_xtime(),         # [K0..K15 (16), K'0..K'15 (16), rcon']
        roll(33, 17),        # [K'0..K'15 (16), rcon', K0..K15 (16)]
        *[pop()] * 16,       # [K'0..K'15 (16), rcon']
    )

    return seq(col0, push_const(12), repeat_loop(rest_step), finish)


def aes128_encrypt_block() -> Widget:
    """FIPS 197 AES-128 single-block encryption (all 10 rounds + key expansion).

    Stack input (bottom -> top): 16 key bytes [K0..K15], then 16 plaintext bytes [P0..P15].
    Stack output (bottom -> top): 16 ciphertext bytes [C0..C15].
    """
    # Insert rcon = 1 between K(16) and P(16), run initial AddRoundKey, push round r = 1
    setup = seq(
        push_const(1),
        roll(17, 1),         # [K(16), rcon=1, S(16)]
        _aes_add_round_key(),
        push_const(1),       # [K(16), rcon=1, S(16), r=1]
    )

    # Loop while r < 11 (rounds 1..10)
    cond = seq(dup(), push_const(11), swap(), greater())

    round_body = wrap_widgets(
        [
            roll(34, 1),                         # [r, K(16), rcon, S(16)]
            _aes_sub_bytes(),
            _aes_shift_rows(),
            # MixColumns on rounds 1..9 (10 > r)
            pick(34),
            push_const(10),
            swap(),
            greater(),
            if_nonzero(_aes_mix_columns(), empty_widget()),
            # Advance key schedule: move S(16) beneath K(16)+rcon, expand, move S(16) back
            roll(33, 16),                        # [r, S(16), K(16), rcon]
            _aes_next_round_key(),               # [r, S(16), K'(16), rcon']
            roll(33, 17),                        # [r, K'(16), rcon', S(16)]
            _aes_add_round_key(),
            # Pull r back to top and increment
            roll(34, 33),
            push_const(1),
            add(),                               # [K'(16), rcon', S'(16), r+1]
        ],
        max_row_width=180,
    )

    cleanup = seq(
        pop(),               # drop r=11 -> [K(16), rcon, C(16)]
        roll(33, 16),        # [C(16), K(16), rcon]
        *[pop()] * 17,       # [C(16)]
    )

    return seq(setup, while_loop(cond, round_body), cleanup)


def _aes_inv_sbox_table() -> list[int]:
    """Compute the inverse 256-byte FIPS 197 S-box from the forward S-box."""
    sbox = _aes_sbox_table()
    inv = [0] * 256
    for i, v in enumerate(sbox):
        inv[v] = i
    return inv


def aes_inv_sbox() -> Widget:
    """FIPS 197 InvSubBytes lookup: [byte] -> [INV_SBOX[byte]]."""
    return lookup_table(_aes_inv_sbox_table())


def _aes_inv_shift_rows() -> Widget:
    """InvShiftRows on top 16 column-major state bytes [s0..s15]."""
    perm = [0, 13, 10, 7, 4, 1, 14, 11, 8, 5, 2, 15, 12, 9, 6, 3]
    parts: list[Widget] = []
    for i, src in enumerate(perm):
        parts.append(pick(16 - src + i))
    parts.append(roll(32, 16))
    parts.append(drop_n(16))
    return seq(*parts)


def _aes_inv_mix_one_column() -> Widget:
    """InvMixColumns on top 4 bytes [a0, a1, a2, a3] using Daemen-Rijmen decomposition.

    Pre-adds u = xtime(xtime(a0^a2)) to (a0, a2) and v = xtime(xtime(a1^a3)) to (a1, a3),
    then applies forward `_aes_mix_one_column()`.
    """
    # Stack: [a0(4), a1(3), a2(2), a3(1)]
    calc_u = seq(pick(4), pick(3), xor_bits(8), aes_xtime(), aes_xtime())  # [a0,a1,a2,a3, u]
    calc_v = seq(pick(4), pick(3), xor_bits(8), aes_xtime(), aes_xtime())  # [a0,a1,a2,a3, u, v]
    # Now [a0(6), a1(5), a2(4), a3(3), u(2), v(1)]
    # Push [a0^u, a1^v, a2^u, a3^v], then drop old 6 items!
    pre_xor = seq(
        pick(6), pick(3), xor_bits(8),   # [..., u, v, a0^u] (shift +1)
        pick(6), pick(3), xor_bits(8),   # [..., u, v, a0^u, a1^v] (shift +2)
        pick(6), pick(5), xor_bits(8),   # [..., u, v, a0^u, a1^v, a2^u] (shift +3)
        pick(6), pick(5), xor_bits(8),   # [..., u, v, a0^u, a1^v, a2^u, a3^v] (shift +4)
        roll(10, 4),
        drop_n(6),
    )
    return wrap_widgets([calc_u, calc_v, pre_xor, _aes_mix_one_column()], max_row_width=140)


def _aes_inv_mix_columns() -> Widget:
    """Apply InvMixColumns across all 4 columns of top 16 bytes [s0..s15] in a single loop."""
    step = seq(
        roll(17, 1),
        _aes_inv_mix_one_column(),
        roll(16, 4),
        roll(17, -1),
    )
    return seq(push_const(4), repeat_loop(step))


def _aes_inv_sub_bytes() -> Widget:
    """Apply InvSBox to top 16 bytes [s0..s15] using a single loop."""
    step = seq(pick(17), aes_inv_sbox(), swap())
    return seq(push_const(16), repeat_loop(step), roll(32, 16), drop_n(16))


def _aes_add_round_key_pop() -> Widget:
    """XOR top 16 state bytes with 16 round-key bytes directly below them, consuming the key:
    [K0..K15 (16), S0..S15 (16)] -> [S'0..S'15 (16)].
    """
    # Stack during loop: [K(16), S(16), S'0..S'_{i-1}(i), rem(1)]
    # Constant depths: K_i at 33, S_i at 17 (18 after picking K_i).
    step = seq(pick(33), pick(18), xor_bits(8), swap())
    return seq(push_const(16), repeat_loop(step), roll(48, 16), drop_n(32))


def _aes_next_round_key_keep() -> Widget:
    """Expand AES-128 round key while preserving the previous key on the stack:
    [K_r (16), rcon (1)] -> [K_r (16), K_{r+1} (16), xtime(rcon) (1)].
    """
    col0 = wrap_widgets(
        [
            pick(17), pick(5), aes_sbox(), xor_bits(8), pick(2), xor_bits(8),
            pick(17), pick(5), aes_sbox(), xor_bits(8),
            pick(17), pick(5), aes_sbox(), xor_bits(8),
            pick(17), pick(9), aes_sbox(), xor_bits(8),
        ],
        max_row_width=140,
    )
    rest_step = seq(pick(18), pick(6), xor_bits(8), swap())
    # After repeat_loop(12): [K_r(16), rcon(1), K_{r+1}(16)] -> pull rcon to top and advance it
    finish = seq(roll(17, -1), aes_xtime())
    return seq(col0, push_const(12), repeat_loop(rest_step), finish)


def aes128_decrypt_block() -> Widget:
    """FIPS 197 AES-128 single-block decryption (all 10 rounds + pre-expanded key schedule).

    Stack input (bottom -> top): 16 key bytes [K0..K15], then 16 ciphertext bytes [C0..C15].
    Stack output (bottom -> top): 16 plaintext bytes [P0..P15].
    """
    # 1. Move C(16) beneath K0(16), expand K0 -> K0..K10 on stack, pull C(16) back to top
    expand_step = seq(roll(18, 1), _aes_next_round_key_keep(), roll(34, -1))
    setup = seq(
        roll(32, 16),        # [C(16), K0(16)]
        push_const(1),       # [C(16), K0(16), rcon=1]
        push_const(10),
        repeat_loop(expand_step),  # [C(16), K0..K10 (176), rcon]
        pop(),               # drop rcon -> [C(16), K0..K10 (176)]
        roll(192, -16),      # pull C(16) to top -> [K0..K10 (176), S(16)]
        _aes_add_round_key_pop(),  # consume K10 -> [K0..K9 (160), S(16)]
        push_const(1),       # round r = 1..10
    )

    cond = seq(dup(), push_const(11), swap(), greater())

    round_body = wrap_widgets(
        [
            roll(17, 1),                         # [K_rem..., r, S(16)]
            _aes_inv_shift_rows(),
            _aes_inv_sub_bytes(),
            roll(17, -1),                        # [K_rem..., S(16), r]
            roll(33, 1),                         # [K_older..., r, K_cur(16), S(16)]
            _aes_add_round_key_pop(),            # [K_older..., r, S'(16)]
            pick(17),
            push_const(10),
            swap(),
            greater(),                           # MixColumns on rounds 1..9 (10 > r)
            if_nonzero(_aes_inv_mix_columns(), empty_widget()),
            roll(17, -1),                        # [K_older..., S''(16), r]
            push_const(1),
            add(),
        ],
        max_row_width=180,
    )

    return seq(setup, while_loop(cond, round_body), pop())


def aes128_emit_block() -> Widget:
    """Pop 16 block bytes [b0..b15] (b15 on top) and print 32 lowercase hex characters."""
    parts: list[Widget] = []
    for rem in range(16, 0, -1):
        if rem > 1:
            parts.append(roll(rem, rem - 1))
        parts.append(emit_hex_byte())
    return seq(*parts)
