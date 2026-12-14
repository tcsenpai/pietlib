# Changelog

All notable changes to `pietlib` are documented here.

## [0.4.1] - 2026-12-14

### Changed
- Added `wrap_ops()` in `pietlib.core` and enabled automatic wrapping in `lookup_table()` (>250 ops) plus wrapped `sha256_compress()` / `sha256_emit_digest()` rows, shrinking large crypto/REPL canvases dramatically.
- Replaced per-pixel Python loops in `make_grid()`, `Widget.blit_into()`, and `write_png()` with row-slice operations (~30x faster grid assembly).
- Added a conservative coarse-grid fast path to `decorate_mondrian()` for canvases >500k codels (builds & decorates 15M-codel canvases in seconds while staying 100% sound).

## [0.4.0] - 2026-12-14

### Added
- `pietlib.mem`: compile-time named stack `Frame` (`from_stack`, `alloc`, `get`, `set`, `temp`, `if_nonzero`, `while_loop`, `repeat_loop`, `cleanup`) and O(1)-size dynamic `array_get`/`array_set`.
- `pietlib.crypto` / `pietlib.aes`: `aes128_decrypt_block` (FIPS 197 with pre-expanded round keys and Daemen-Rijmen `InvMixColumns`), multi-block `sha256_init`/`sha256_compress`/`sha256_blocks`/`sha256_pad_blocks`, `hmac_sha256`/`hmac_sha256_prepare`, and `xorshift32`.
- `pietlib.encoding`: branchless `decode_hex_byte`, `emit_base64_bytes`/`emit_base64_rem1`/`emit_base64_rem2` with `=` padding, `decode_base64_char`/`decode_base64_quad`, and Bitcoin `emit_base58_u32`/`emit_base58_bytes`.
- `pietlib.art`: `compute_safe_mask` (static abstract-interpretation reachability BFS + 1-codel isolation guard) and `decorate_mondrian` BSP post-processor.

### Changed
- `pick(depth)` and `poke(depth)` now use negative pull-rolls (`roll(d, -1)`), reducing `npiet` runtime from O(d^2) to O(d).

## [0.3.0] - 2026-12-14

### Added
- `pietlib.math`: comparisons (`eq`, `neq`, `gt`, `lt`, `lte`, `gte`), `neg`, `abs_`, branchless `sign`, `min_`, `max_`, `clamp`, `divmod_`, `gcd`, `isqrt`, `pow_int`.
- `pietlib.stack`: `poke`, `drop_n`, `dup2`, `swap2`, `reverse_n`.
- `pietlib.text`: `in_range`, `is_digit`, `is_upper`, `is_lower`, `is_alpha`, safe branchless `to_upper`/`to_lower`, `parse_hex_nibble`.
- `pietlib.io`: `emit_binary`, `emit_str_z`, `read_until`, `parse_uint_line`.
- Automatic linear op fusion in `seq()`.

## [0.2.1] - 2026-12-14

### Added
- `pietlib.aes`: FIPS 197 `aes128_encrypt_block`, `aes128_emit_block`, `aes_sbox`, `aes_xtime`.

## [0.2.0] - 2026-12-14

### Added
- `pietlib.bits`, `pietlib.encoding`, and `pietlib.crypto` (including FIPS 180-4 `sha256_block`, `mod_pow`, `crc32`, `adler32`, `fnv1a_32`, `djb2`).
- `npiet` 32-bit signed `roll` workaround via `u32()` normalization and 16-bit split bitwise ops.

## [0.1.0] - 2026-12-14

### Added
- Initial release (`core`, `stack`, `flow`, `io`, `text`, `entropy`).
