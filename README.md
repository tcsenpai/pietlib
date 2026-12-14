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
- `pietlib.stack` — `push_const`, `dup`, `pop`, `swap`, `rot`, `unrot`, `over`, `nip`, `tuck`, `roll`, arithmetic and comparisons
- `pietlib.flow` — `if_nonzero`, `if_zero`, `if_eq`, `switch_case`, `while_loop`, `repeat_loop`
- `pietlib.io` — `read_num`, `read_char`, `out_num`, `out_char`, `emit_char`, `emit_str`, `emit_newline`, `emit_digit`, `emit_hex_nibble`, `emit_hex_from_entropy`
- `pietlib.text` — branchless `lookup_table`, `lookup_char`, `emit_from_alphabet`, `ascii_to_upper`
- `pietlib.entropy` — `read_entropy_mod`, `split_entropy` for consuming external OS entropy from stdin

## Running tests

The test suite runs every gadget on `npiet`, `pietcc -i`, and native binaries compiled with `pietcc`:

```bash
uv run --no-sync python -m unittest discover -s tests -v
```

## License

MIT
