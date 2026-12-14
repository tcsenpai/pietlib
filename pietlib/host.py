"""Piet Host-Bridge (PHB/1) runtime runner.

Launches a Piet painting (via `npiet -q`) or compiled native Piet binary, forwards normal
stdout bytes directly to the user's terminal, and serves PHB/1 syscall frames
(`\\x1e<OPCODE><PAYLOAD>\\x1f`) over stdin/stdout.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from typing import BinaryIO, Sequence, TextIO

from .sys import (
    OP_CD,
    OP_EXEC,
    OP_EXEC_CAPTURE,
    OP_GETENV,
    OP_PWD,
    OP_RAND,
    OP_READLINE,
    OP_SETENV,
    OP_TIME,
    OP_UNSETENV,
    PHB_END,
    PHB_EOT,
    PHB_START,
)


def _enable_readline() -> None:
    """Enable interactive line editing and history when running attached to a TTY."""
    try:
        import readline  # noqa: F401
    except ImportError:
        pass


def _resolve_command(target: str, interpreter: str | None = None) -> list[str]:
    if interpreter:
        return [interpreter, target]
    if target.lower().endswith((".png", ".ppm", ".gif")):
        npiet = shutil.which("npiet")
        if not npiet:
            raise FileNotFoundError("npiet not found on PATH; pass --interpreter or compile with pietcc")
        return [npiet, "-q", target]
    return [target]


def run_host(
    cmd: Sequence[str],
    *,
    cwd: str | None = None,
    env: dict[str, str] | None = None,
    stdin_text: TextIO | None = None,
    stdout_bin: BinaryIO | None = None,
    stderr_bin: BinaryIO | None = None,
    interactive: bool | None = None,
) -> int:
    """Run a Piet process under the PHB/1 host bridge until it exits.

    Returns the Piet process exit code.
    """
    work_dir = os.path.abspath(cwd or os.getcwd())
    host_env = dict(os.environ if env is None else env)
    in_stream = sys.stdin if stdin_text is None else stdin_text
    out_stream = sys.stdout.buffer if stdout_bin is None else stdout_bin
    err_stream = sys.stderr.buffer if stderr_bin is None else stderr_bin

    is_tty = bool(getattr(in_stream, "isatty", lambda: False)()) if interactive is None else interactive
    if is_tty:
        _enable_readline()

    proc = subprocess.Popen(
        list(cmd),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=None,
        bufsize=0,
    )
    assert proc.stdin is not None and proc.stdout is not None

    def send(data: bytes) -> None:
        try:
            proc.stdin.write(data)
            proc.stdin.flush()
        except BrokenPipeError:
            pass

    def handle_syscall(opcode: str, payload_bytes: bytes) -> None:
        nonlocal work_dir
        payload = payload_bytes.decode("utf-8", errors="replace")

        if opcode == OP_READLINE:
            out_stream.flush()
            if is_tty and in_stream is sys.stdin:
                try:
                    line = input()
                except KeyboardInterrupt:
                    out_stream.write(b"^C\n")
                    out_stream.flush()
                    send(b"\n")
                    return
                except EOFError:
                    out_stream.write(b"\n")
                    out_stream.flush()
                    send(bytes([PHB_EOT]))
                    return
                send((line + "\n").encode("utf-8"))
            else:
                line = in_stream.readline()
                if line == "":
                    send(bytes([PHB_EOT]))
                else:
                    if not line.endswith("\n"):
                        line += "\n"
                    send(line.encode("utf-8"))

        elif opcode == OP_EXEC:
            out_stream.flush()
            try:
                if is_tty and out_stream is sys.stdout.buffer:
                    res = subprocess.run(
                        payload,
                        shell=True,
                        cwd=work_dir,
                        env=host_env,
                    )
                    rc = res.returncode
                else:
                    res = subprocess.run(
                        payload,
                        shell=True,
                        cwd=work_dir,
                        env=host_env,
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                    )
                    if res.stdout:
                        out_stream.write(res.stdout)
                        out_stream.flush()
                    if res.stderr:
                        err_stream.write(res.stderr)
                        err_stream.flush()
                    rc = res.returncode
            except KeyboardInterrupt:
                rc = 130
            send(f"{rc}\n".encode("ascii"))

        elif opcode == OP_EXEC_CAPTURE:
            res = subprocess.run(
                payload,
                shell=True,
                cwd=work_dir,
                env=host_env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
            data = res.stdout or b""
            send(f"{res.returncode}\n{len(data)}\n".encode("ascii") + data)

        elif opcode == OP_CD:
            target = payload.strip() or os.path.expanduser("~")
            target = os.path.expanduser(target)
            candidate = target if os.path.isabs(target) else os.path.abspath(os.path.join(work_dir, target))
            if os.path.isdir(candidate):
                work_dir = candidate
                host_env["PWD"] = work_dir
                send(b"0\n")
            else:
                err_stream.write(f"cd: no such directory: {target}\n".encode("utf-8"))
                err_stream.flush()
                send(b"1\n")

        elif opcode == OP_PWD:
            send((work_dir + "\n").encode("utf-8"))

        elif opcode == OP_GETENV:
            val = host_env.get(payload, "")
            # Strip embedded newlines so response stays single-line
            val = val.replace("\n", " ").replace("\r", "")
            send((val + "\n").encode("utf-8"))

        elif opcode == OP_SETENV:
            if "=" in payload:
                k, v = payload.split("=", 1)
                if k:
                    host_env[k] = v
            send(b"0\n")

        elif opcode == OP_UNSETENV:
            host_env.pop(payload, None)
            send(b"0\n")

        elif opcode == OP_TIME:
            send(f"{int(time.time())}\n".encode("ascii"))

        elif opcode == OP_RAND:
            try:
                count = max(0, min(4096, int(payload.strip() or "0")))
            except ValueError:
                count = 0
            send(os.urandom(count))

        else:
            err_stream.write(f"piet-host: unknown syscall opcode {opcode!r}\n".encode("utf-8"))
            err_stream.flush()
            send(b"1\n")

    in_frame = False
    frame_buf = bytearray()

    try:
        while True:
            byte = proc.stdout.read(1)
            if not byte:
                break
            b = byte[0]
            if not in_frame:
                if b == PHB_START:
                    in_frame = True
                    frame_buf.clear()
                else:
                    out_stream.write(byte)
                    if b in (10, 32, 36, 58, 62):  # flush promptly on prompts / newlines
                        out_stream.flush()
            else:
                if b == PHB_END:
                    in_frame = False
                    if frame_buf:
                        op = chr(frame_buf[0])
                        handle_syscall(op, bytes(frame_buf[1:]))
                    frame_buf.clear()
                else:
                    frame_buf.append(b)
        out_stream.flush()
    finally:
        for pipe in (proc.stdin, proc.stdout):
            try:
                pipe.close()
            except OSError:
                pass
        proc.wait()

    return proc.returncode


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print("Usage: piet-host <painting.png | binary>", file=sys.stderr)
        return 0 if args else 2
    target = args[0]
    cmd = _resolve_command(target)
    return run_host(cmd)


if __name__ == "__main__":
    raise SystemExit(main())
