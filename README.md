# pietlib

A zero-dependency Python library for building [Piet](https://www.dangermouse.net/esoteric/piet.html) programs from reusable compile-time gadgets.

Piet has no runtime imports or functions: every program is a single 2D bitmap. `pietlib` lets you compose stack ops, control flow, lookup tables, bitwise math, encoding, and cryptographic primitives (including SHA-256 and AES-128) as isolated rectangular `Widget` blocks, then writes the result directly to a lossless 24-bit RGB PNG using Python's standard library.

## Install

```bash
uv add "pietlib @ git+https://github.com/tcsenpai/pietlib.git"
```

Or pin a release tag:

```bash
uv add "pietlib @ git+https://github.com/tcsenpai/pietlib.git@v0.3.0"
```

Requires Python 3.11+. To run generated PNGs, install [`npiet`](https://github.com/gleitz/npiet) or [`pietcc`](https://github.com/pwang00/pietcc).

## Examples

### Countdown loop

```python
from pietlib import (
    dup,
    emit_char,
    emit_newline,
    emit_str,
    finalize_program,
    out_num,
    read_num,
    repeat_loop,
    seq,
    write_png,
)

prog = seq(
    emit_str("count: "),
    read_num(),
    repeat_loop(seq(dup(), out_num(), emit_char(" "))),
    emit_newline(),
)

grid = finalize_program(prog)
write_png(grid, "countdown.png", codel_size=1)
write_png(grid, "countdown_art.png", codel_size=8)
```

```bash
echo 5 | npiet -q countdown.png
# count: 4 3 2 1 0
```

### SHA-256 in Piet

```python
from pietlib import (
    emit_newline,
    finalize_program,
    read_num,
    seq,
    sha256_block,
    sha256_emit_digest,
    sha256_pad_bytes,
    write_png,
)

prog = seq(
    *[read_num() for _ in range(16)],
    sha256_block(),
    sha256_emit_digest(),
    emit_newline(),
)
write_png(finalize_program(prog), "sha256.png")
```

```bash
python3 -c 'from pietlib import sha256_pad_bytes; print("\n".join(map(str, sha256_pad_bytes(b"abc"))))' \
  | npiet -q sha256.png
# ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad
```

### AES-128 in Piet

```python
from pietlib import (
    aes128_emit_block,
    aes128_encrypt_block,
    emit_newline,
    finalize_program,
    read_num,
    seq,
    write_png,
)

# Reads 16 key bytes then 16 plaintext bytes (0..255) from stdin
prog = seq(
    *[read_num() for _ in range(32)],
    aes128_encrypt_block(),
    aes128_emit_block(),
    emit_newline(),
)
write_png(finalize_program(prog), "aes128.png")
```

```bash
# NIST FIPS 197 Appendix B test vector
python3 -c '
k = bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c")
p = bytes.fromhex("3243f6a8885a308d313198a2e0370734")
print("\n".join(str(b) for b in k + p))
' | npiet -q aes128.png
# 3925841d02dc09fbdc118597196a0b32
```

## Layout model

Every helper returns a `Widget(grid, entry_y, exit_y)`:

- Execution enters at `(0, entry_y)` and leaves at `(width - 1, exit_y)` heading right through white lead-in/lead-out codels.
- Horizontal instruction lanes are 1 codel tall, so exit codels never depend on Codel Chooser (`CC`) parity.
- `if_nonzero`, `while_loop`, and `stack_rows` route control flow with white corridors and black clockwise mirrors, allowing arbitrary nesting.
- `lookup_table` uses `roll` to index tables in a single 1-codel-tall branchless strip.
- `push_const(n)` factors values `> 12` recursively (`a * b + r`) to keep block areas compact.
- `seq()` automatically fuses adjacent pure-linear `ops_widget`s into a single chromatic strip without white gaps.
- `finalize_program(widget)` prepends a chromatic `(0, 0)` start codel and appends a minimal 3-codel halting trap.

## Modules

- `pietlib.core` — 20-color palette, `Widget`, `ops_widget`, linear-fusing `seq`, `stack_rows`, `wrap_widgets`, `halt_widget`, `finalize_program`, `write_png`
- `pietlib.stack` — `push_const`, `dup`, `dup2`, `pop`, `drop_n`, `swap`, `swap2`, `rot`, `unrot`, `over`, `nip`, `tuck`, `pick`, `poke`, `reverse_n`, `roll`, arithmetic and comparisons
- `pietlib.math` — `eq`, `neq`, `gt`, `lt`, `lte`, `gte`, `neg`, `abs_`, `sign`, `min_`, `max_`, `clamp`, `divmod_`, `gcd`, `isqrt`, `pow_int`
- `pietlib.flow` — `if_nonzero`, `if_zero`, `if_eq`, `switch_case`, `while_loop`, `repeat_loop`
- `pietlib.io` — `read_num`, `read_char`, `read_until`, `parse_uint_line`, `out_num`, `out_char`, `emit_char`, `emit_str`, `emit_str_z`, `emit_newline`, `emit_digit`, `emit_binary`, `emit_hex_nibble`, `emit_hex_from_entropy`
- `pietlib.text` — branchless `lookup_table`, `lookup_char`, `emit_from_alphabet`, `in_range`, `is_digit`, `is_upper`, `is_lower`, `is_alpha`, `to_upper`, `to_lower`, `parse_hex_nibble`
- `pietlib.entropy` — `read_entropy_mod`, `split_entropy` for consuming external OS entropy from stdin
- `pietlib.bits` — `mask_bits`, `u32`, `shl`, `shr`, `shr_u32`, `not_bits`, `rotr_bits`, `rotl_bits`, `xor_bits`, `and_bits`, `or_bits`, `xor_low_byte`
- `pietlib.encoding` — MSB-first `emit_hex_fixed`, `emit_hex_byte`, `emit_hex_u32`, `emit_base32_char`, `emit_base64_char`, `emit_base64_triple`
- `pietlib.crypto` — `mod_pow` (RSA / Diffie-Hellman), `adler32_*`, `djb2_*`, `fnv1a_32_*`, `crc32_*` (IEEE 802.3), `luhn_check_digit`, `caesar_lower`, `xor_byte`, and FIPS 180-4 `sha256_block` / `sha256_emit_digest` / `sha256_pad_bytes`
- `pietlib.aes` — FIPS 197 `aes128_encrypt_block`, `aes128_emit_block`, `aes_sbox`, `aes_xtime` (re-exported from `pietlib.crypto` and `pietlib`)

## Compatibility notes

- **32-bit values in `npiet`**: stock `npiet` stores stack entries as 64-bit `long`, but its `roll` command uses a 32-bit `int` temporary variable (`val`), which sign-extends values `>= 2^31`, and its `mod` uses C truncated `%`. All 32-bit helpers in `pietlib` normalize values back to `[0, 2^32 - 1]` and split wide bitwise ops into 16-bit halves so programs produce identical results on stock `npiet` and `pietcc`.
- **Security**: cryptographic primitives here are verified against official test vectors, but Piet is an esoteric language and is neither constant-time nor hardened against side channels. Use them for fun, education, and puzzles—not production secrets.

## Tests

The test suite verifies every module against Python's standard library (`hashlib.sha256`, `zlib`, `base64`, `pow`) and official NIST FIPS 197 AES-128 test vectors on `npiet` and `pietcc`:

```bash
uv run --no-sync python -m unittest discover -s tests -v
```

## License

MIT
