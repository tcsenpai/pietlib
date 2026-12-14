# pietlib

A small, zero-dependency Python library for building [Piet](https://www.dangermouse.net/esoteric/piet.html) programs out of reusable compile-time gadgets.

Piet has no runtime imports or functions: every program is a single 2D bitmap. `pietlib` lets you compose stack operations, conditionals, loops, lookup tables, and I/O helpers as isolated rectangular `Widget` blocks, then renders the result straight to a lossless 24-bit RGB PNG (no Pillow required).

## Install

```bash
uv add "pietlib @ git+https://github.com/tcsenpai/pietlib.git"
```

Or with pip:

```bash
pip install "git+https://github.com/tcsenpai/pietlib.git"
```

Requires Python 3.11+. To run the generated PNGs, use an interpreter or compiler like [`npiet`](https://github.com/gleitz/npiet) or [`pietcc`](https://github.com/pwang00/pietcc).

## Quick example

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

# Read N from stdin and count down N-1 .. 0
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

Run it:

```bash
echo 5 | npiet -q countdown.png
# count: 4 3 2 1 0
```

## How it works

Every helper returns a `Widget(grid, entry_y, exit_y)`:

- Execution enters on the left at `(0, entry_y)` moving right through a white lead-in codel.
- Execution leaves on the right at `(width - 1, exit_y)` moving right through a white lead-out codel.
- Horizontal instruction lanes use 1-codel-tall chromatic blocks, so exit codels do not depend on the Codel Chooser (`CC`) state.
- `if_nonzero`, `while_loop`, and `stack_rows` route control flow using white corridors and black clockwise mirrors, which means branches and loops nest cleanly without leaking state.
- `lookup_table` uses `roll` to index a stack table in a single 1-codel-tall row with no branches.
- `push_const(n)` factors numbers larger than 12 recursively (`a * b + r`) to keep block areas small.
- `finalize_program(widget)` prepends a chromatic `(0, 0)` start codel and appends a minimal 3-codel halting trap.

## Modules

- `pietlib.core` — 20-color palette, `Widget`, `ops_widget`, `seq`, `stack_rows`, `wrap_widgets`, `halt_widget`, `finalize_program`, `write_png`
- `pietlib.stack` — `push_const`, `dup`, `pop`, `swap`, `rot`, `unrot`, `over`, `nip`, `tuck`, `pick`, `roll`, arithmetic and comparisons
- `pietlib.flow` — `if_nonzero`, `if_zero`, `if_eq`, `switch_case`, `while_loop`, `repeat_loop`
- `pietlib.io` — `read_num`, `read_char`, `out_num`, `out_char`, `emit_char`, `emit_str`, `emit_newline`, `emit_digit`, `emit_hex_nibble`, `emit_hex_from_entropy`
- `pietlib.text` — branchless `lookup_table`, `lookup_char`, `emit_from_alphabet`, `ascii_to_upper`
- `pietlib.entropy` — `read_entropy_mod`, `split_entropy` for consuming external OS entropy from stdin
- `pietlib.bits` — `mask_bits`, `u32`, `shl`, `shr`, `shr_u32`, `not_bits`, `rotr_bits`, `rotl_bits`, `xor_bits`, `and_bits`, `or_bits`, `xor_low_byte`
- `pietlib.encoding` — MSB-first `emit_hex_fixed`, `emit_hex_byte`, `emit_hex_u32`, `emit_base32_char`, `emit_base64_char`, `emit_base64_triple`
- `pietlib.crypto` — `mod_pow` (RSA / Diffie-Hellman), `adler32_*`, `djb2_*`, `fnv1a_32_*`, `crc32_*` (IEEE 802.3), `luhn_check_digit`, `caesar_lower`, `xor_byte`, and FIPS 180-4 `sha256_block` / `sha256_emit_digest`

Note on 32-bit math in `npiet`: stock `npiet` stores stack values as 64-bit `long`, but its `roll` implementation uses a 32-bit `int` temporary variable, which sign-extends values `>= 2^31`, and its `mod` uses C truncated `%`. All 32-bit helpers in `pietlib.bits`, `pietlib.encoding`, and `pietlib.crypto` normalize values back to `[0, 2^32 - 1]` and split wide bitwise ops into 16-bit halves so they run identically on stock `npiet` and `pietcc`.

## Running tests

The test suite verifies all modules against Python's stdlib (`hashlib.sha256`, `zlib`, `base64`, `pow`) on `npiet` and `pietcc`:

```bash
uv run --no-sync python -m unittest discover -s tests -v
```

## License

MIT
