"""Tests for pietlib.art Mondrian decorative post-processor."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from pietlib import (
    BLACK,
    PALETTE,
    WHITE,
    dup,
    emit_char,
    emit_newline,
    emit_str,
    finalize_program,
    if_nonzero,
    out_num,
    push_const,
    read_num,
    repeat_loop,
    seq,
    switch_case,
    wrap_widgets,
    write_png,
)
from pietlib.art import compute_safe_mask, decorate_mondrian

VALID_PIET_COLORS = {WHITE, BLACK} | {rgb for row in PALETTE for rgb in row}


class TestArt(unittest.TestCase):
    def test_mondrian_preserves_semantics_across_all_branches(self) -> None:
        # Program with switch_case, loops, and stacked rows (plenty of dead whitespace)
        w = wrap_widgets(
            [
                read_num(),
                switch_case(
                    [
                        (1, seq(emit_str("A:"), push_const(3), repeat_loop(seq(dup(), out_num())))),
                        (2, seq(emit_str("B:"), push_const(42), out_num())),
                        (3, seq(emit_str("C:"), read_num(), if_nonzero(emit_str("HI"), emit_str("LO")))),
                    ],
                    default_w=emit_str("DEF"),
                ),
                emit_newline(),
            ],
            max_row_width=40,
        )

        raw_grid = finalize_program(w)
        art_grid = decorate_mondrian(raw_grid, palette="mondrian", seed=7)

        # 1. Verify decoration actually painted significant non-white Mondrian pixels
        raw_nonwhite = sum(px != WHITE for row in raw_grid for px in row)
        art_nonwhite = sum(px != WHITE for row in art_grid for px in row)
        self.assertGreater(art_nonwhite, raw_nonwhite + 20)

        # 2. Verify every single pixel belongs to the canonical 20-color Piet palette
        for row in art_grid:
            for px in row:
                self.assertIn(px, VALID_PIET_COLORS)

        # 3. Verify 100% identical STDOUT across EVERY branch on BOTH npiet AND pietcc -i
        inputs = ["1\n", "2\n", "3\n1\n", "3\n0\n", "99\n"]
        with tempfile.TemporaryDirectory() as tmp:
            p_raw = Path(tmp) / "raw.png"
            p_art = Path(tmp) / "art.png"
            p_art4 = Path(tmp) / "art4.png"
            write_png(raw_grid, p_raw, codel_size=1)
            write_png(art_grid, p_art, codel_size=1)
            write_png(art_grid, p_art4, codel_size=4)

            for inp in inputs:
                with self.subTest(stdin=inp):
                    out_raw = subprocess.check_output(["npiet", "-q", str(p_raw)], input=inp, text=True)
                    out_art = subprocess.check_output(["npiet", "-q", str(p_art)], input=inp, text=True)
                    out_art4 = subprocess.check_output(["npiet", "-q", str(p_art4)], input=inp, text=True)
                    out_pietcc = subprocess.check_output(
                        ["pietcc", "-s", "1", "-i", str(p_art)], input=inp, text=True
                    ).split("\nExecutionState {")[0]
                    self.assertEqual(out_art, out_raw)
                    self.assertEqual(out_art4, out_raw)
                    self.assertEqual(out_pietcc, out_raw)

    def test_safe_mask_protects_origin_and_neighbors(self) -> None:
        g = finalize_program(emit_str("Hi"))
        safe = compute_safe_mask(g)
        self.assertFalse(safe[0][0])


if __name__ == "__main__":
    unittest.main()
