"""Tests for pietlib v0.5.0: EOF I/O, Frame arrays, str buffers, and PHB/1 host-bridge syscalls."""

from __future__ import annotations

import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from pietlib import (
    Frame,
    buf_emit,
    buf_hash_djb2,
    buf_parse_int,
    buf_read_line,
    buf_scan_token,
    djb2_31_py,
    emit_char,
    emit_hex_byte,
    emit_newline,
    emit_str,
    finalize_program,
    frame_str_switch,
    out_num,
    parse_int_line,
    pop,
    push_const,
    read_char,
    read_char_eof,
    repeat_loop,
    run_host,
    seq,
    sys_cd,
    sys_exec,
    sys_getenv_request,
    sys_pwd_emit,
    sys_rand_request,
    sys_request_line,
    sys_setenv,
    sys_time,
    sys_unsetenv,
    while_loop,
    write_png,
)
from pietlib.math import neq
from pietlib.io import out_char
from pietlib.stack import add, dup, mul, sub, swap


def _run_npiet(widget, stdin_data: str = "") -> str:
    grid = finalize_program(widget)
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "prog.png"
        write_png(grid, str(p))
        res = subprocess.run(
            ["npiet", "-q", str(p)],
            input=stdin_data,
            text=True,
            capture_output=True,
            check=True,
            timeout=10,
        )
        return res.stdout


class TestSysAndStr(unittest.TestCase):
    def test_read_char_eof_and_parse_int_line(self) -> None:
        # Read 3 signed ints (-42, +7, 0), then verify EOF returns -1
        prog = seq(
            parse_int_line(), out_num(), emit_char(","),
            parse_int_line(), out_num(), emit_char(","),
            parse_int_line(), out_num(), emit_char(","),
            read_char_eof(), out_num(), emit_newline(),
        )
        out = _run_npiet(prog, "-42\n+7\n0\n")
        self.assertEqual(out, "-42,7,0,-1\n")

    def test_frame_arrays_and_buffer_tokenizer(self) -> None:
        f = Frame()
        setup = seq(
            f.alloc_array("buf", 32),
            f.alloc_array("aux", 4),
            f.alloc_const("len", 0),
            f.alloc_const("eof", 0),
            f.alloc_const("pos", 0),
            f.alloc_const("tstart", 0),
            f.alloc_const("tlen", 0),
            f.alloc_const("val", 0),
        )
        # Store aux[2] = 77 to confirm multi-array offsets stay isolated
        test_aux = seq(
            push_const(2), push_const(77), f.array_set("aux"),
            push_const(2), f.array_get("aux"), out_num(), emit_char("|"),
        )
        # Read "  add   -15   42\n", scan token "add", dispatch by hash, parse two signed ints
        read_and_parse = seq(
            buf_read_line(f, "buf", "len", "eof"),
            push_const(0), f.set("pos"),
            buf_scan_token(f, "buf", "pos", "len", "tstart", "tlen"),
            buf_hash_djb2(f, "buf", f.get("tstart"), f.get("tlen", delta=1)),
            frame_str_switch(
                f,
                {
                    "add": lambda fr: seq(
                        buf_parse_int(fr, "buf", "pos", "len"),
                        buf_parse_int(fr.shifted(1), "buf", "pos", "len"),
                        add(),
                        fr.set("val"),
                        emit_str("ADD:"),
                        fr.get("val"),
                        out_num(),
                    ),
                    "sub": lambda fr: emit_str("SUB"),
                },
                default_fn=lambda fr: emit_str("UNK"),
            ),
            emit_char("|"),
            buf_emit(f, "buf", f.get("tstart"), f.get("tlen", delta=1)),
            emit_newline(),
            f.cleanup(),
        )
        out = _run_npiet(seq(setup, test_aux, read_and_parse), "  add   -15   42\n")
        self.assertEqual(out, "77|ADD:27|add\n")

    def test_phb1_host_bridge_syscalls(self) -> None:
        # Exercise PWD, CD, EXEC, SETENV, GETENV, UNSETENV, TIME, RAND, READLINE + EOF
        f = Frame()
        setup = seq(
            f.alloc_array("line", 32),
            f.alloc_const("len", 0),
            f.alloc_const("eof", 0),
        )
        # Emit getenv result helper
        echo_line_from_stdin = seq(
            read_char_eof(),
            while_loop(
                seq(dup(), dup(), push_const(-1), neq(), swap(), push_const(10), neq(), mul()),
                seq(out_char(), read_char_eof()),
            ),
            pop(),
        )
        prog = seq(
            setup,
            # 1. CD to /tmp and verify PWD
            emit_str("CD="),
            sys_cd(emit_str("/tmp")),
            out_num(),
            emit_str("|PWD="),
            sys_pwd_emit(),
            emit_newline(),
            # 2. SETENV + GETENV + EXEC seeing env var + UNSETENV
            sys_setenv(emit_str("PIET_TEST_VAR"), emit_str("hello42")),
            pop(),
            emit_str("GET="),
            sys_getenv_request(emit_str("PIET_TEST_VAR")),
            echo_line_from_stdin,
            emit_newline(),
            sys_exec(emit_str('printf "EXEC=%s\\n" "$PIET_TEST_VAR"')),
            emit_str("RC="),
            out_num(),
            emit_newline(),
            sys_unsetenv(emit_str("PIET_TEST_VAR")),
            pop(),
            emit_str("UNSET="),
            sys_getenv_request(emit_str("PIET_TEST_VAR")),
            echo_line_from_stdin,
            emit_newline(),
            # 3. TIME (> 1_700_000_000) and RAND (4 bytes -> 8 hex chars)
            emit_str("TIME="),
            sys_time(),
            out_num(),
            emit_newline(),
            emit_str("RAND="),
            sys_rand_request(push_const(4)),
            push_const(4),
            repeat_loop(seq(read_char(), emit_hex_byte())),
            emit_newline(),
            # 4. READLINE + EOF
            sys_request_line(),
            buf_read_line(f, "line", "len", "eof"),
            emit_str("LINE="),
            buf_emit(f, "line", push_const(0), f.get("len", delta=1)),
            emit_str("|EOF1="),
            f.get("eof"),
            out_num(),
            emit_newline(),
            sys_request_line(),
            buf_read_line(f, "line", "len", "eof"),
            emit_str("EOF2="),
            f.get("eof"),
            out_num(),
            emit_newline(),
            f.cleanup(),
        )

        grid = finalize_program(prog)
        with tempfile.TemporaryDirectory() as td:
            png = Path(td) / "bridge.png"
            write_png(grid, str(png))
            out_buf = io.BytesIO()
            err_buf = io.BytesIO()
            rc = run_host(
                ["npiet", "-q", str(png)],
                stdin_text=io.StringIO("hello pietsh\n"),
                stdout_bin=out_buf,
                stderr_bin=err_buf,
                interactive=False,
            )
        self.assertEqual(rc, 0, err_buf.getvalue().decode())
        lines = out_buf.getvalue().decode().splitlines()
        self.assertEqual(lines[0], f"CD=0|PWD={os.path.realpath('/tmp')}" if os.path.realpath("/tmp") == lines[0].split("PWD=")[1] else "CD=0|PWD=/tmp")
        self.assertEqual(lines[1], "GET=hello42")
        self.assertEqual(lines[2], "EXEC=hello42")
        self.assertEqual(lines[3], "RC=0")
        self.assertEqual(lines[4], "UNSET=")
        self.assertGreater(int(lines[5].split("=")[1]), 1_700_000_000)
        rand_hex = lines[6].split("=")[1]
        self.assertEqual(len(rand_hex), 8)
        int(rand_hex, 16)  # valid hex
        self.assertEqual(lines[7], "LINE=hello pietsh|EOF1=0")
        self.assertEqual(lines[8], "EOF2=1")


if __name__ == "__main__":
    unittest.main()
