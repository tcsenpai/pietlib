"""Tests for pietlib.mem (Frame named locals + dynamic array_get/array_set)."""

from __future__ import annotations

import unittest

from pietlib import (
    add,
    dup,
    emit_char,
    emit_newline,
    lt,
    mul,
    out_num,
    pop,
    push_const,
    seq,
)
from pietlib.mem import Frame, array_get, array_set
from tests.test_crypto_bits import run_npiet_and_pietcc


class TestMem(unittest.TestCase):
    def assertDual(self, widget, expected: str) -> None:
        out_n, out_p = run_npiet_and_pietcc(widget)
        self.assertEqual(out_n, expected)
        self.assertEqual(out_p, expected)

    def test_frame_locals_loops_and_cleanup(self) -> None:
        # Compute sum(1..10) = 55 and 5! = 120 using Frame without a single manual pick/roll!
        f = Frame()
        w = seq(
            f.alloc_const("acc", 0),
            f.alloc_const("i", 1),
            f.alloc_const("fact", 1),
            # while i < 11: acc += i; if i < 6: fact *= i; i += 1
            f.while_loop(
                lambda g: seq(g.get("i"), push_const(11), lt()),
                lambda g: seq(
                    g.get("acc"), g.get("i", delta=1), add(), g.set("acc"),
                    g.get("i"), push_const(6), lt(),
                    g.if_nonzero(lambda h: seq(h.get("fact"), h.get("i", delta=1), mul(), h.set("fact"))),
                    g.get("i"), push_const(1), add(), g.set("i"),
                ),
            ),
            # Also test Frame.repeat_loop auto-shift (+1 for loop counter)
            push_const(3),
            f.repeat_loop(lambda g: seq(g.get("acc"), push_const(10), add(), g.set("acc"))),
            # Keep only acc (55+30=85) and fact (120)
            f.cleanup(keep=("acc", "fact")),
            out_num(), emit_char(","), out_num(), emit_newline(),
        )
        self.assertDual(w, "120,85\n")

    def test_dynamic_array_get_and_set(self) -> None:
        # Array [10, 20, 30, 40]: read idx 0 & 3, write idx 1 = 99 & idx 3 = 77, read all 4
        w = seq(
            push_const(10), push_const(20), push_const(30), push_const(40),
            push_const(0), array_get(4), out_num(), emit_char(","),
            push_const(3), array_get(4), out_num(), emit_char("|"),
            push_const(1), push_const(99), array_set(4),
            push_const(3), push_const(77), array_set(4),
            push_const(0), array_get(4), out_num(), emit_char(","),
            push_const(1), array_get(4), out_num(), emit_char(","),
            push_const(2), array_get(4), out_num(), emit_char(","),
            push_const(3), array_get(4), out_num(),
            pop(), pop(), pop(), pop(),
            emit_newline(),
        )
        self.assertDual(w, "10,40|10,99,30,77\n")


if __name__ == "__main__":
    unittest.main()
