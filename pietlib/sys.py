"""Piet Host-Bridge Protocol (PHB/1) syscall widgets.

Allows Piet programs to invoke OS capabilities (exec, cd, pwd, env, time, random,
line input) over standard stdin/stdout when launched through `pietlib.host`.

Wire format emitted by Piet on STDOUT:
    \\x1e <OPCODE_CHAR> <PAYLOAD_BYTES> \\x1f
Normal bytes outside \\x1e...\\x1f are forwarded directly to the user's terminal.
"""

from __future__ import annotations

from .core import Widget, empty_widget, seq
from .flow import while_loop
from .io import emit_char, out_char, out_num, parse_int_line, read_char_eof
from .math import neq
from .stack import dup, mul, pop, push_const, swap

PHB_START = 0x1E  # ASCII Record Separator (RS)
PHB_END = 0x1F    # ASCII Unit Separator (US)
PHB_EOT = 0x04    # ASCII End of Transmission (EOT / Ctrl-D)

OP_READLINE = "I"
OP_EXEC = "E"
OP_EXEC_CAPTURE = "X"
OP_CD = "C"
OP_PWD = "P"
OP_GETENV = "G"
OP_SETENV = "S"
OP_UNSETENV = "U"
OP_TIME = "T"
OP_RAND = "R"


def sys_begin(opcode: str) -> Widget:
    """Emit PHB/1 frame header `\\x1e<opcode>`."""
    if len(opcode) != 1:
        raise ValueError(f"Syscall opcode must be 1 ASCII char, got {opcode!r}")
    return seq(push_const(PHB_START), out_char(), emit_char(opcode))


def sys_end() -> Widget:
    """Emit PHB/1 frame terminator `\\x1f`."""
    return seq(push_const(PHB_END), out_char())


def sys_frame(opcode: str, payload_w: Widget | None = None) -> Widget:
    """Wrap `payload_w` in a complete PHB/1 syscall frame `\\x1e<opcode><payload>\\x1f`."""
    if payload_w is None:
        return seq(sys_begin(opcode), sys_end())
    return seq(sys_begin(opcode), payload_w, sys_end())


def sys_request_line() -> Widget:
    """Request one user input line from host (`OP_READLINE`).

    Host replies with `<line>\\n`, or `\\x04` on EOF / Ctrl-D.
    """
    return sys_frame(OP_READLINE)


def sys_exec(cmd_payload_w: Widget) -> Widget:
    """Execute an OS shell command via host (`OP_EXEC`) and push its integer exit code."""
    return seq(sys_frame(OP_EXEC, cmd_payload_w), parse_int_line())


def sys_cd(path_payload_w: Widget | None = None) -> Widget:
    """Change host working directory (`OP_CD`) and push status (`0` ok, `1` error)."""
    return seq(sys_frame(OP_CD, path_payload_w), parse_int_line())


def sys_pwd_emit() -> Widget:
    """Query host working directory (`OP_PWD`) and stream it directly to STDOUT (no newline)."""
    # Stack: [ch] -> keep ch intact and push (ch != -1) * (ch != 10)
    cond_clean = seq(
        dup(),
        dup(),
        push_const(-1),
        neq(),
        swap(),
        push_const(10),
        neq(),
        mul(),
    )
    body = seq(out_char(), read_char_eof())
    return seq(sys_frame(OP_PWD), read_char_eof(), while_loop(cond_clean, body), pop())


def sys_getenv_request(name_payload_w: Widget) -> Widget:
    """Request an OS environment variable (`OP_GETENV`); host replies `<value>\\n` on STDIN."""
    return sys_frame(OP_GETENV, name_payload_w)


def sys_setenv(key_payload_w: Widget, val_payload_w: Widget) -> Widget:
    """Set an OS environment variable (`OP_SETENV`) in host process; pushes status `0`."""
    payload = seq(key_payload_w, emit_char("="), val_payload_w)
    return seq(sys_frame(OP_SETENV, payload), parse_int_line())


def sys_unsetenv(key_payload_w: Widget) -> Widget:
    """Unset an OS environment variable (`OP_UNSETENV`) in host process; pushes status `0`."""
    return seq(sys_frame(OP_UNSETENV, key_payload_w), parse_int_line())


def sys_time() -> Widget:
    """Query host Unix epoch seconds (`OP_TIME`) and push integer timestamp."""
    return seq(sys_frame(OP_TIME), parse_int_line())


def sys_rand_request(count_w: Widget) -> Widget:
    """Request `count` raw random bytes from host CSPRNG (`OP_RAND`).

    `count_w` pushes `count` onto the stack; host replies with `count` raw bytes on STDIN.
    """
    return sys_frame(OP_RAND, seq(count_w, out_num()))
