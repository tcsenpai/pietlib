# pietlib

A zero-dependency Python standard library for compiling structured programs into [Piet](https://www.dangermouse.net/esoteric/piet.html) bitmaps.

**Showroom & release journal:** [tcsenpai.github.io/pietlib](https://tcsenpai.github.io/pietlib/)

Piet has no runtime imports or functions: every program is a single 2D image. `pietlib` lets you compose named stack frames, arrays, control flow, string tokenizers, bitwise math, encodings, cryptography (SHA-256, HMAC-SHA256, AES-128), OS host-bridge syscalls, and Mondrian art decoration, then emits a lossless 24-bit RGB PNG using Python's standard library.

[![pietsh: a working Unix shell compiled into a Mondrian Piet painting](examples/pietsh/pietsh_art.png)](examples/pietsh/README.md)

*Above: [`pietsh_art.png`](examples/pietsh/README.md), a real Unix shell compiled with `pietlib` into an executable Mondrian painting (5074×1211 codels).*

## Install

```bash
uv add "pietlib @ git+https://github.com/tcsenpai/pietlib.git@v0.5.0"
```

Requires Python 3.11+. To run generated PNGs, install [`npiet`](https://github.com/gleitz/npiet) or [`pietcc`](https://github.com/pwang00/pietcc).

## Built with `pietlib`

| Project | What it is |
| --- | --- |
| [**`pietsh`**](https://github.com/tcsenpai/pietsh) | Real interactive Unix shell compiled into a Mondrian Piet painting (`pietsh_art.png`) with `$VAR`/`$?` expansion, in-Piet SHA-256/Base64/calc, and real OS command execution via `piet-host`. Also included in [`examples/pietsh/`](examples/pietsh/README.md). |
| [**`pietfleur`**](https://github.com/tcsenpai/pietfleur) | Poetic API key generator compiled into an executable Mondrian Piet painting consuming external `/dev/urandom` entropy. |

## Standard library

| Area | Modules | Highlights |
| --- | --- | --- |
| **Core & layout** | `core`, `flow` | 20-color palette, `Widget`, linear-fusing `seq`, `wrap_ops`, `stack_rows`, `finalize_program`, `write_png`; nestable `if_nonzero`, `switch_case`, `while_loop`, `repeat_loop` |
| **Stack & memory** | `stack`, `mem` | Forth-style stack ops (`pick`, `poke`, `roll`, `reverse_n`); compile-time named `Frame` with scalar slots, multi-arrays (`alloc_array`), `alloc_zeros`, and O(1)-width `array_get`/`array_set` |
| **Math & text** | `math`, `text`, `str` | Comparisons, `clamp`, `gcd`, `isqrt`, `pow_int`; branchless `lookup_table`, ASCII classifiers/case; 31-bit DJB2 hashing, `frame_str_switch`, Frame byte-buffer tokenizer (`buf_read_line`, `buf_scan_token`, `buf_parse_int`) |
| **I/O & OS bridge** | `io`, `entropy`, `sys`, `host` | EOF-safe `read_char_eof`, `parse_int_line`, `emit_str`, `emit_binary`; external entropy splitting; PHB/1 syscall widgets (`sys_exec`, `sys_cd`, `sys_pwd_emit`, `sys_setenv`, `sys_rand_request`) and the `piet-host` runner |
| **Bits & encoding** | `bits`, `encoding` | 16-bit split `and`/`or`/`xor`/`not`/`rotr`/`rotl`, `u32`; hex encode/decode, Base32, RFC 4648 Base64 encode/decode with `=` padding, Bitcoin Base58 |
| **Cryptography** | `crypto`, `aes` | FIPS 180-4 SHA-256 (single & multi-block), RFC 2104 HMAC-SHA256, FIPS 197 AES-128 encrypt & decrypt, `mod_pow`, `crc32`, `adler32`, `fnv1a_32`, `djb2`, `xorshift32` |
| **Art** | `art` | `compute_safe_mask` (static abstract-interpretation reachability BFS) and `decorate_mondrian` BSP post-processor with provably identical execution |

## Examples

### 1. Named locals + Mondrian decoration

```python
from pietlib import (
    Frame, add, decorate_mondrian, emit_newline,
    finalize_program, lt, out_num, push_const, seq, write_png,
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

### 2. SHA-256 and AES-128

```python
from pietlib import (
    emit_newline, finalize_program, read_num,
    seq, sha256_block, sha256_emit_digest, write_png,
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

For multi-block hashes use `sha256_blocks()` + `sha256_pad_blocks()`, for MACs use `hmac_sha256()`, and for FIPS 197 AES-128 use `aes128_encrypt_block()` / `aes128_decrypt_block()` + `aes128_emit_block()`.

### 3. Host-bridged OS syscalls (`pietlib.sys` + `pietlib.host`)

Because Piet has only `stdin`/`stdout`, `pietlib.sys` frames OS requests as `\x1e<OP><PAYLOAD>\x1f` and `piet-host` executes them on the host:

```python
from pietlib import (
    emit_newline, emit_str, finalize_program,
    out_num, seq, sys_exec, sys_pwd_emit, write_png,
)

prog = seq(
    emit_str("cwd: "), sys_pwd_emit(), emit_newline(),
    sys_exec(emit_str("uname -s")),
    emit_str("rc: "), out_num(), emit_newline(),
)
write_png(finalize_program(prog), "hello_sys.png")
```

```bash
uv run piet-host hello_sys.png
```

See [`examples/pietsh/README.md`](examples/pietsh/README.md) for the full interactive Unix shell built on this protocol.

## How the layout works

Every helper returns a `Widget(grid, entry_y, exit_y)` entering at `(0, entry_y)` and exiting at `(width - 1, exit_y)` heading right:

- **CC-invariant 1-row lanes**: horizontal instruction strips are 1 codel tall, so Codel Chooser parity never changes exit geometry; `seq()` fuses adjacent linear strips with zero white gaps.
- **Pure-white clockwise mirrors**: `if_nonzero`, `while_loop`, and `stack_rows` route control flow with black corner mirrors and white slides, allowing arbitrary nesting.
- **Branchless tables & factored constants**: `lookup_table` uses `roll` in a single wrapped strip; `push_const(n)` recursively factors values `> 12` (`a * b + r`).
- **Sound Mondrian art**: `decorate_mondrian` runs a static abstract-interpretation BFS over all reachable `(block, DP)` and `(white, DP)` states, dilates the active mask by 1 codel, and paints BSP Mondrian panels only inside provably unreachable regions.

## Compatibility notes

- **32-bit `roll` in `npiet`**: stock `npiet` stores stack values as 64-bit `long`, but its `roll` uses a signed 32-bit `int` temporary variable and its `mod` uses C truncated `%`. `pietlib` normalizes 32-bit values via `u32()` and splits wide bitwise ops into 16-bit halves so output matches across `npiet` and `pietcc`.
- **`in_char` in `pietcc -i`**: `pietcc`'s interpreter consumes a full line per `in_char`, whereas `npiet` and `pietcc` native binaries read byte-by-byte.
- **Security**: cryptographic gadgets match official FIPS/RFC vectors, but Piet is an esoteric language with no side-channel or constant-time guarantees—use them for learning and experiments, not production secrets.

## Tests

```bash
uv run --no-sync python -m unittest discover -s tests -v
```

Verifies every module against Python's stdlib (`hashlib`, `hmac`, `zlib`, `base64`, `pow`) and NIST FIPS 197 vectors across `npiet` and `pietcc`.

## License

MIT
