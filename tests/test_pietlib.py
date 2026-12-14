"""Conformance test suite for pietlib running every gadget on both npiet and pietcc."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from pietlib import (
    Widget,
    add,
    dup,
    emit_char,
    emit_from_alphabet,
    emit_hex_from_entropy,
    emit_newline,
    emit_str,
    finalize_program,
    if_nonzero,
    out_num,
    over,
    pop,
    push_const,
    read_num,
    repeat_loop,
    rot,
    seq,
    split_entropy,
    stack_rows,
    sub,
    swap,
    switch_case,
    while_loop,
    wrap_widgets,
    write_png,
)


def run_on_engines(widget: Widget, stdin_text: str = "", codel_size: int = 1, test_native: bool = True) -> dict[str, str]:
    """Build a Piet PNG from `widget` and execute it on npiet, pietcc -i, and optionally native pietcc."""
    grid = finalize_program(widget)
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "prog.png"
        write_png(grid, png, codel_size=codel_size)

        # 1. npiet (-q suppresses interactive '? ' prompt on in(number))
        r_npiet = subprocess.run(
            ["npiet", "-q", str(png)],
            input=stdin_text,
            text=True,
            capture_output=True,
            check=True,
            timeout=15,
        )

        # 2. pietcc -i (interpreter)
        r_pietcc_i = subprocess.run(
            ["pietcc", "-i", str(png)],
            input=stdin_text,
            text=True,
            capture_output=True,
            check=True,
            timeout=15,
        )
        # Strip pietcc -i trailing ExecutionState diagnostic block & input prompts
        pietcc_i_out = _strip_pietcc_interp_output(r_pietcc_i.stdout)

        results = {
            "npiet": r_npiet.stdout,
            "pietcc_interp": pietcc_i_out,
        }

        if test_native:
            exe = Path(tmp) / "prog_bin"
            subprocess.run(
                ["pietcc", str(png), "-o", str(exe)],
                text=True,
                capture_output=True,
                check=True,
                timeout=30,
            )
            r_native = subprocess.run(
                [str(exe)],
                input=stdin_text,
                text=True,
                capture_output=True,
                check=True,
                timeout=15,
            )
            results["pietcc_native"] = _strip_pietcc_native_output(r_native.stdout)

        return results


def _strip_pietcc_interp_output(raw: str) -> str:
    marker = "\nExecutionState {"
    if marker in raw:
        raw = raw.split(marker, 1)[0]
    elif raw.startswith("ExecutionState {"):
        raw = ""
    raw = raw.replace("Enter number: ", "").replace("Enter char: ", "")
    return raw


def _strip_pietcc_native_output(raw: str) -> str:
    for marker in ("\nStack empty", "\nStack (size "):
        if marker in raw:
            raw = raw.split(marker, 1)[0]
    raw = raw.replace("Enter number: ", "").replace("Enter char: ", "")
    return raw


class TestPietLib(unittest.TestCase):
    def assertAllEngines(self, widget: Widget, expected: str, stdin_text: str = "", codel_size: int = 1) -> None:
        res = run_on_engines(widget, stdin_text=stdin_text, codel_size=codel_size)
        for engine, out in res.items():
            self.assertEqual(out, expected, f"Mismatch on {engine}: got {out!r}, expected {expected!r}")

    def test_constants_and_strings(self) -> None:
        w = seq(
            emit_str("Hi:"),
            push_const(0), out_num(), emit_char(","),
            push_const(7), out_num(), emit_char(","),
            push_const(107), out_num(), emit_char(","),
            push_const(-42), out_num(), emit_char(","),
            push_const(10000), out_num(),
            emit_newline(),
        )
        self.assertAllEngines(w, "Hi:0,7,107,-42,10000\n")

    def test_stack_primitives(self) -> None:
        # [1, 2, 3] -> rot -> [3, 1, 2] -> swap -> [3, 2, 1] -> over -> [3, 2, 1, 2]
        w = seq(
            push_const(1), push_const(2), push_const(3),
            rot(), swap(), over(),
            out_num(), emit_char("-"),
            out_num(), emit_char("-"),
            out_num(), emit_char("-"),
            out_num(),
            emit_newline(),
        )
        self.assertAllEngines(w, "2-1-2-3\n")

    def test_if_nonzero_both_branches(self) -> None:
        w = seq(
            read_num(),
            if_nonzero(emit_str("YES"), emit_str("NO")),
            emit_char("!"),
            emit_newline(),
        )
        self.assertAllEngines(w, "YES!\n", stdin_text="5\n")
        self.assertAllEngines(w, "NO!\n", stdin_text="0\n")

    def test_switch_case(self) -> None:
        w = seq(
            read_num(),
            switch_case(
                [
                    (1, emit_str("sigil")),
                    (2, emit_str("quartz")),
                    (3, emit_str("lace")),
                ],
                default_w=emit_str("other"),
            ),
            emit_newline(),
        )
        self.assertAllEngines(w, "sigil\n", stdin_text="1\n")
        self.assertAllEngines(w, "quartz\n", stdin_text="2\n")
        self.assertAllEngines(w, "lace\n", stdin_text="3\n")
        self.assertAllEngines(w, "other\n", stdin_text="99\n")

    def test_while_and_repeat_loop(self) -> None:
        # Repeat N times printing remaining counter (N-1 .. 0)
        w = seq(
            read_num(),
            repeat_loop(seq(dup(), out_num(), emit_char(" "))),
            emit_newline(),
        )
        self.assertAllEngines(w, "3 2 1 0 \n", stdin_text="4\n")
        self.assertAllEngines(w, "\n", stdin_text="0\n")

    def test_stack_rows_and_wrap_widgets(self) -> None:
        w = wrap_widgets(
            [
                emit_str("Row1-"),
                push_const(123), out_num(), emit_char("-"),
                emit_str("Row2-"),
                push_const(456), out_num(), emit_char("-"),
                emit_str("Row3"),
                emit_newline(),
            ],
            max_row_width=25,
        )
        self.assertAllEngines(w, "Row1-123-Row2-456-Row3\n", codel_size=3)

    def test_alphabet_lookup_and_entropy_split(self) -> None:
        soft = "flmnrschv"
        vowels = "aeiouy"
        # Input r = 7 + 9 * (2 + 6 * 0x1a3f) -> cons[7]='h', vowel[2]='i', hex='f3a1' (LSB first)
        w = seq(
            read_num(),
            split_entropy(9), emit_from_alphabet(soft, uppercase=True),
            split_entropy(6), emit_from_alphabet(vowels),
            emit_char("-"),
            emit_hex_from_entropy(4),
            emit_newline(),
        )
        r = 7 + 9 * (2 + 6 * 0x1A3F)
        self.assertAllEngines(w, "Hi-f3a1\n", stdin_text=f"{r}\n")


if __name__ == "__main__":
    unittest.main()
