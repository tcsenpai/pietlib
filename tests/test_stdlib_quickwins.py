"""Tests for stdlib quick wins (#1 math, #2 stack, #3 text, #4 io, #5 seq fusion)."""

from __future__ import annotations

import unittest

from pietlib import (
    abs_,
    add,
    clamp,
    divmod_,
    drop_n,
    dup,
    dup2,
    emit_binary,
    emit_char,
    emit_newline,
    emit_str_z,
    eq,
    gcd,
    gt,
    gte,
    is_alpha,
    is_digit,
    is_lower,
    is_upper,
    isqrt,
    lt,
    lte,
    max_,
    min_,
    neg,
    neq,
    out_char,
    out_num,
    parse_hex_nibble,
    parse_uint_line,
    poke,
    pow_int,
    push_const,
    read_until,
    repeat_loop,
    reverse_n,
    seq,
    sign,
    swap2,
    to_lower,
    to_upper,
)
from tests.test_crypto_bits import run_npiet_and_pietcc


class TestStdlibQuickWins(unittest.TestCase):
    def assertDual(self, widget, expected: str, stdin_text: str = "") -> None:
        out_n, out_p = run_npiet_and_pietcc(widget, stdin_text=stdin_text)
        self.assertEqual(out_n, expected, f"npiet mismatch: {out_n!r}")
        self.assertEqual(out_p, expected, f"pietcc mismatch: {out_p!r}")

    def test_seq_linear_fusion_compacts_width(self) -> None:
        # 4 single-op widgets: without fusion each would add lead-in/out + sep + landing (4*4+3 = 19)
        w = seq(push_const(3), dup(), add(), dup())
        self.assertIsNotNone(w.ops)
        self.assertEqual(w.height, 1)
        # W + 3(push3) + 1(dup) + 1(add) + 1(dup) + 1(landing) + W = 9 codels!
        self.assertEqual(w.width, 9)

    def test_math_comparisons_and_number_theory(self) -> None:
        w = seq(
            push_const(5), push_const(5), eq(), out_num(),
            push_const(5), push_const(4), neq(), out_num(),
            push_const(3), push_const(7), lt(), out_num(),
            push_const(7), push_const(7), lte(), out_num(),
            push_const(8), push_const(7), gt(), out_num(),
            push_const(7), push_const(8), gte(), out_num(),
            emit_char("|"),
            push_const(-12), abs_(), out_num(), emit_char(","),
            push_const(9), neg(), out_num(), emit_char(","),
            push_const(-5), sign(), out_num(), emit_char(","),
            push_const(0), sign(), out_num(), emit_char(","),
            push_const(42), sign(), out_num(), emit_char("|"),
            push_const(9), push_const(4), min_(), out_num(), emit_char(","),
            push_const(9), push_const(4), max_(), out_num(), emit_char(","),
            push_const(25), push_const(0), push_const(10), clamp(), out_num(), emit_char(","),
            push_const(-3), push_const(0), push_const(10), clamp(), out_num(), emit_char("|"),
            push_const(17), push_const(5), divmod_(), out_num(), emit_char(":"), out_num(), emit_char("|"),
            push_const(48), push_const(18), gcd(), out_num(), emit_char(","),
            push_const(0), isqrt(), out_num(), emit_char(","),
            push_const(1), isqrt(), out_num(), emit_char(","),
            push_const(15), isqrt(), out_num(), emit_char(","),
            push_const(16), isqrt(), out_num(), emit_char(","),
            push_const(3), push_const(5), pow_int(), out_num(),
            emit_newline(),
        )
        self.assertDual(w, "111110|12,-9,-1,0,1|4,9,10,0|2:3|6,0,1,3,4,243\n")

    def test_stack_poke_dup2_swap2_drop_reverse(self) -> None:
        # [10, 20, 30] -> push 99, poke(3) -> [99, 20, 30] -> reverse_n(3) -> [30, 20, 99]
        # -> push 1, push 2, swap2 -> [30, 1, 2, 20, 99] -> dup2 -> [30, 1, 2, 20, 99, 20, 99]
        # -> drop_n(2) -> [30, 1, 2, 20, 99]
        w = seq(
            push_const(10), push_const(20), push_const(30),
            push_const(99), poke(3),
            reverse_n(3),
            push_const(1), push_const(2),
            swap2(),
            dup2(),
            drop_n(2),
            out_num(), emit_char(","),
            out_num(), emit_char(","),
            out_num(), emit_char(","),
            out_num(), emit_char(","),
            out_num(),
            emit_newline(),
        )
        self.assertDual(w, "99,20,2,1,30\n")

    def test_text_classification_case_and_hex(self) -> None:
        w = seq(
            push_const(ord("5")), is_digit(), out_num(),
            push_const(ord("A")), is_upper(), out_num(),
            push_const(ord("z")), is_lower(), out_num(),
            push_const(ord("M")), is_alpha(), out_num(),
            push_const(ord("!")), is_alpha(), out_num(),
            emit_char("|"),
            push_const(ord("a")), to_upper(), out_char(),
            push_const(ord("5")), to_upper(), out_char(),
            push_const(ord("Z")), to_lower(), out_char(),
            push_const(ord("!")), to_lower(), out_char(),
            emit_char("|"),
            push_const(ord("0")), parse_hex_nibble(), out_num(), emit_char(","),
            push_const(ord("a")), parse_hex_nibble(), out_num(), emit_char(","),
            push_const(ord("F")), parse_hex_nibble(), out_num(), emit_char(","),
            push_const(ord("g")), parse_hex_nibble(), out_num(),
            emit_newline(),
        )
        self.assertDual(w, "11110|A5z!|0,10,15,-1\n")

    def test_io_binary_and_str_z_dual(self) -> None:
        w = seq(
            push_const(0xA5), emit_binary(8), emit_char("|"),
            push_const(0), push_const(ord("K")), push_const(ord("O")), emit_str_z(),
            emit_newline(),
        )
        self.assertDual(w, "10100101|OK\n")

    def test_io_read_until_and_parse_uint_byte_stream(self) -> None:
        from pietlib import swap
        from tests.test_crypto_bits import run_npiet

        # Byte-stream stdin via in_char (note: pietcc -i reads 1 line per in_char, while
        # npiet and pietcc native scanf("%c") consume raw byte streams)
        w = seq(
            parse_uint_line(), out_num(), emit_char("|"),
            read_until(ord("\n")),
            dup(), out_num(), emit_char(":"),
            repeat_loop(seq(swap(), out_char())),
            emit_newline(),
        )
        self.assertEqual(run_npiet(w, stdin_text="4207\nabc\n"), "4207|3:cba\n")


if __name__ == "__main__":
    unittest.main()
