# pietlib

A zero-dependency Python library for building [Piet](https://www.dangermouse.net/esoteric/piet.html) programs from reusable compile-time gadgets.

Piet has no runtime imports or functions: every program is a single 2D bitmap. `pietlib` lets you compose stack ops, named stack frames, dynamic arrays, control flow, bitwise math, encodings, cryptography (SHA-256, HMAC-SHA256, AES-128 encrypt/decrypt), and optional Mondrian art decoration, then writes the result directly to a lossless 24-bit RGB PNG using Python's standard library.

## Install

```bash
uv add "pietlib @ git+https://github.com/tcsenpai/pietlib.git@v0.5.0"
```

Or track `main`:

```bash
uv add "pietlib @ git+https://github.com/tcsenpai/pietlib.git"
```

Requires Python 3.11+. To run generated PNGs, install [`npiet`](https://github.com/gleitz/npiet) or [`pietcc`](https://github.com/pwang00/pietcc).

## Examples

### Named locals with `Frame` + Mondrian decoration

```python
from pietlib import (
    Frame,
    add,
    decorate_mondrian,
    emit_newline,
    finalize_program,
    lt,
    out_num,
    push_const,
    seq,
    write_png,
)

# Sum 1..10 without manual pick/roll offsets
f = Frame()
prog = seq(
    f.alloc_const("acc", 0),
    f.alloc_const("i", 1),
    f.while_loop(
        lambda g: seq(g.get("i"), push_const(11), lt()),
        lambda g: seq(
            g.get("acc"), g.get("i", delta=1), add(), g.set("acc"),
            g.get("i"), push_const(1), add(), g.set("i"),
        ),
    ),
    f.cleanup(keep=("acc",)),
    out_num(),
    emit_newline(),
)

grid = decorate_mondrian(finalize_program(prog), palette="mondrian", seed=42)
write_png(grid, "sum10.png", codel_size=1)
write_png(grid, "sum10_art.png", codel_size=8)
```

```bash
npiet -q sum10.png
# 55
```

### SHA-256 and HMAC-SHA256

```python
from pietlib import (
    emit_newline,
    finalize_program,
    read_num,
    seq,
    sha256_block,
    sha256_emit_digest,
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

For multi-block messages use `sha256_blocks()` + `sha256_pad_blocks()`; for RFC 2104 MACs use `hmac_sha256()` + `hmac_sha256_prepare()`.

### AES-128 encrypt & decrypt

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

Swap `aes128_encrypt_block()` for `aes128_decrypt_block()` to decrypt.

### Host-bridged OS programs & shell (`pietlib.sys` + `pietlib.host`)

Piet has no native syscalls, only `stdin` and `stdout`. `pietlib.sys` and `pietlib.host` define a minimal framing protocol (`PHB/1`: `\x1e<OP><PAYLOAD>\x1f`) so a Piet PNG can own all application logic (REPL, parsing, variables, math, crypto) while delegating OS syscalls (`exec`, `cd`, `pwd`, `env`, `time`, `rand`, line input) to a thin host runner:

```python
from pietlib import (
    emit_newline,
    emit_str,
    finalize_program,
    out_num,
    seq,
    sys_exec,
    sys_pwd_emit,
    write_png,
)

# Everything here compiles into the PNG; piet-host only executes the OS syscall frames
prog = seq(
    emit_str("cwd: "),
    sys_pwd_emit(),
    emit_newline(),
    sys_exec(emit_str("uname -s")),
    emit_str("rc: "),
    out_num(),
    emit_newline(),
)
write_png(finalize_program(prog), "hello_sys.png")
```

```bash
uv run piet-host hello_sys.png
```

For a full working Unix shell compiled into a Mondrian Piet painting, see [`examples/pietsh.py`](examples/pietsh.py):

- **Inside the PNG (`pietsh_art.png`)**: the REPL loop, prompt rendering (`cwd` + non-zero `[rc]`), `#` comment stripping, `$VAR`/`$?`/`$#` expansion, an 8-slot variable table stored on the Piet stack, whitespace tokenizer, 31-bit DJB2 command dispatch, shell metacharacter detection (`|`, `>`, `<`, `;`, `&`), and built-ins (`echo`, `calc`, `hex`, `b64`, padded FIPS 180-4 `sha256`, `vars`, `help`, `exit`).
- **In `piet-host` (`pietlib.host`)**: only the OS bridge (reading interactive lines with `readline`, running external commands via `subprocess.run`, keeping `cwd` and `env`, and serving timestamps or `/dev/urandom` bytes on request).

```bash
uv run python examples/pietsh.py
uv run piet-host pietsh_art.png
```

## Built with `pietlib`

- [**`pietfleur`**](https://github.com/tcsenpai/pietfleur) — Poetic API key generator compiled into an executable Mondrian Piet painting consuming external `/dev/urandom` entropy.
- [**`examples/pietsh.py`**](examples/pietsh.py) — Working Unix shell compiled into a Piet painting using `pietlib.sys` and `pietlib.host`.

## Layout model

Every helper returns a `Widget(grid, entry_y, exit_y)`:

- Execution enters at `(0, entry_y)` and leaves at `(width - 1, exit_y)` heading right through white lead-in/lead-out codels.
- Horizontal instruction lanes are 1 codel tall, so exit codels never depend on Codel Chooser (`CC`) parity.
- `seq()` fuses adjacent pure-linear `ops_widget`s into a single strip with no white gaps.
- `if_nonzero`, `while_loop`, and `stack_rows` route control flow with white corridors and black clockwise mirrors, allowing arbitrary nesting.
- `lookup_table` uses `roll` to index tables in a single 1-codel-tall branchless strip.
- `push_const(n)` factors values `> 12` recursively (`a * b + r`) to keep block areas compact.
- `finalize_program(widget)` prepends a chromatic `(0, 0)` start codel and appends a minimal 3-codel halting trap.
- `decorate_mondrian(grid)` runs a static abstract-interpretation BFS over reachable `(block, DP)` and `(white, DP)` states, dilates the forbidden mask by 1 codel, and fills only provably unreachable dead zones with Mondrian BSP panels.

## Modules

- `pietlib.core` — 20-color palette, `Widget`, `ops_widget`, linear-fusing `seq`, `wrap_ops`, `stack_rows`, `wrap_widgets`, `halt_widget`, `finalize_program`, `write_png`
- `pietlib.stack` — `push_const`, `dup`, `dup2`, `pop`, `drop_n`, `swap`, `swap2`, `rot`, `unrot`, `over`, `nip`, `tuck`, `pick`, `poke`, `reverse_n`, `roll`, arithmetic and comparisons
- `pietlib.mem` — compile-time named stack `Frame` (scalars, multi-arrays, `switch_case`), `alloc_zeros`, and O(1)-size dynamic `array_get`/`array_set`
- `pietlib.math` — `eq`, `neq`, `gt`, `lt`, `lte`, `gte`, `neg`, `abs_`, `sign`, `min_`, `max_`, `clamp`, `divmod_`, `gcd`, `isqrt`, `pow_int`
- `pietlib.flow` — `if_nonzero`, `if_zero`, `if_eq`, `switch_case`, `while_loop`, `repeat_loop`
- `pietlib.io` — `read_num`, `read_char`, `read_char_eof`, `read_until`, `parse_uint_line`, `parse_int_line`, `out_num`, `out_char`, `emit_char`, `emit_str`, `emit_str_z`, `emit_newline`, `emit_digit`, `emit_binary`, `emit_hex_nibble`, `emit_hex_from_entropy`
- `pietlib.text` — branchless `lookup_table`, `lookup_char`, `emit_from_alphabet`, `in_range`, `is_digit`, `is_upper`, `is_lower`, `is_alpha`, `to_upper`, `to_lower`, `parse_hex_nibble`
- `pietlib.str` — 31-bit DJB2 string hashing (`djb2_31_*`), `str_switch`, `frame_str_switch`, `is_space`, `is_ident`, Frame byte-buffer tokenizer & I/O (`buf_read_line`, `buf_emit`, `buf_hash_djb2`, `buf_skip_spaces`, `buf_scan_token`, `buf_parse_int`)
- `pietlib.sys` — PHB/1 host-bridge syscall widgets (`sys_request_line`, `sys_exec`, `sys_cd`, `sys_pwd_emit`, `sys_getenv_request`, `sys_setenv`, `sys_unsetenv`, `sys_time`, `sys_rand_request`)
- `pietlib.host` — zero-dependency PHB/1 host runner (`run_host`) and `piet-host` CLI for OS-bridged Piet programs
- `pietlib.entropy` — `read_entropy_mod`, `split_entropy` for consuming external OS entropy from stdin
- `pietlib.bits` — `mask_bits`, `u32`, `shl`, `shr`, `shr_u32`, `not_bits`, `rotr_bits`, `rotl_bits`, `xor_bits`, `and_bits`, `or_bits`, `xor_low_byte`
- `pietlib.encoding` — `emit_hex_fixed`/`byte`/`u32`, `decode_hex_byte`, `emit_base32_char`, `emit_base64_bytes` (with `=`/`==` padding), `decode_base64_char`/`quad`, `emit_base58_u32`/`bytes`
- `pietlib.crypto` — `mod_pow`, `adler32_*`, `djb2_*`, `fnv1a_32_*`, `crc32_*`, `luhn_check_digit`, `caesar_lower`, `xor_byte`, `xorshift32`, `sha256_init`/`compress`/`block`/`blocks`/`emit_digest`, `hmac_sha256`
- `pietlib.aes` — FIPS 197 `aes128_encrypt_block`, `aes128_decrypt_block`, `aes128_emit_block`, `aes_sbox`, `aes_inv_sbox`, `aes_xtime`
- `pietlib.art` — `compute_safe_mask`, `decorate_mondrian`, `ART_PALETTES`

## Compatibility notes

- **32-bit values in `npiet`**: stock `npiet` stores stack entries as 64-bit `long`, but its `roll` uses a 32-bit `int` temporary variable (`val`), sign-extending values `>= 2^31`, and its `mod` uses C truncated `%`. All 32-bit helpers in `pietlib` normalize values back to `[0, 2^32 - 1]` and split wide bitwise ops into 16-bit halves so programs produce identical results on stock `npiet` and `pietcc`.
- **`in_char` in `pietcc -i`**: the `pietcc` interpreter consumes one line per `in_char`, whereas `npiet` and `pietcc` native binaries read byte-by-byte.
- **Security**: cryptographic primitives match official FIPS/RFC test vectors, but Piet is an esoteric language and is neither constant-time nor hardened against side channels. Use them for learning, puzzles, and experiments—not production secrets.

## Tests

The test suite verifies every module against Python's stdlib (`hashlib.sha256`, `hmac`, `zlib`, `base64`, `pow`) and NIST FIPS 197 AES-128 test vectors on `npiet` and `pietcc`:

```bash
uv run --no-sync python -m unittest discover -s tests -v
```

## License

MIT
