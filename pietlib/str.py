"""String hashing, classification, and Frame-backed byte buffer helpers for Piet."""

from __future__ import annotations

from typing import Callable, Mapping

from .core import Widget, empty_widget, seq
from .flow import if_nonzero, repeat_loop, switch_case, while_loop
from .io import out_char, read_char_eof
from .math import eq, gt, lt, neq
from .mem import Frame
from .stack import add, dup, eq_const, mod, mul, not_, pop, push_const, roll, rot, sub, swap
from .text import in_range, is_alpha, is_digit

DJB2_31_INIT = 5381
DJB2_31_MOD = 1 << 31  # 2147483648: strictly < 2^31, safe across npiet 32-bit roll


def djb2_31_py(text: str | bytes) -> int:
    """Compile-time 31-bit DJB2 hash matching `djb2_31_init` / `djb2_31_step`."""
    data = text.encode("utf-8") if isinstance(text, str) else text
    h = DJB2_31_INIT
    for b in data:
        h = (h * 33 + b) % DJB2_31_MOD
    return h


def djb2_31_init() -> Widget:
    """Push initial 31-bit DJB2 state (5381)."""
    return push_const(DJB2_31_INIT)


def djb2_31_step() -> Widget:
    """Update 31-bit DJB2 hash: `[h, byte] -> [(h * 33 + byte) % 2^31]`."""
    return seq(swap(), push_const(33), mul(), add(), push_const(DJB2_31_MOD), mod())


def str_switch(
    cases: Mapping[str, Widget],
    default_w: Widget | None = None,
) -> Widget:
    """Dispatch on a 31-bit DJB2 string hash on top of stack, verifying zero hash collisions."""
    hashed: list[tuple[int, Widget]] = []
    seen: dict[int, str] = {}
    for name, widget in cases.items():
        h = djb2_31_py(name)
        if h in seen:
            raise ValueError(f"DJB2-31 hash collision between {seen[h]!r} and {name!r} ({h})")
        seen[h] = name
        hashed.append((h, widget))
    return switch_case(hashed, default_w)


def frame_str_switch(
    frame: Frame,
    cases: Mapping[str, Callable[[Frame], Widget]],
    default_fn: Callable[[Frame], Widget] | None = None,
) -> Widget:
    """Frame-aware string-hash dispatch verifying layout invariance and zero collisions."""
    hashed: list[tuple[int, Callable[[Frame], Widget]]] = []
    seen: dict[int, str] = {}
    for name, fn in cases.items():
        h = djb2_31_py(name)
        if h in seen:
            raise ValueError(f"DJB2-31 hash collision between {seen[h]!r} and {name!r} ({h})")
        seen[h] = name
        hashed.append((h, fn))
    return frame.switch_case(hashed, default_fn)


def is_space() -> Widget:
    """[ch] -> [1 if ch in (' ', '\\t') else 0]."""
    return seq(dup(), eq_const(32), swap(), eq_const(9), add(), not_(), not_())


def is_ident() -> Widget:
    """[ch] -> [1 if ch is ASCII letter, digit, or '_' else 0]."""
    return seq(
        dup(),
        is_alpha(),
        swap(),
        dup(),
        is_digit(),
        swap(),
        eq_const(ord("_")),
        add(),
        add(),
        not_(),
        not_(),
    )


def buf_emit(frame: Frame, buf_name: str, start_w: Widget, count_w: Widget) -> Widget:
    """Emit `count` bytes from `frame`'s array `buf_name` starting at `start` to STDOUT."""
    # Stack before repeat_loop: [idx, rem]
    # Inside repeat_loop (net stack 0): [idx, rem] -> swap -> [rem, idx]
    step = seq(
        swap(),
        dup(),
        frame.array_get(buf_name, delta=2),
        out_char(),
        push_const(1),
        add(),
        swap(),
    )
    return seq(start_w, count_w, repeat_loop(step), pop())


def buf_hash_djb2(frame: Frame, buf_name: str, start_w: Widget, count_w: Widget) -> Widget:
    """Compute 31-bit DJB2 hash of `buf[start .. start+count)` and push `[hash]`."""
    # Stack before repeat_loop: [h, idx, rem]
    step = seq(
        swap(),                              # [h, rem, idx]
        dup(),                               # [h, rem, idx, idx]
        frame.array_get(buf_name, delta=3),  # [h, rem, idx, byte]
        roll(4, -1),                         # [rem, idx, byte, h]
        swap(),                              # [rem, idx, h, byte]
        djb2_31_step(),                      # [rem, idx, h']
        roll(3, 1),                          # [h', rem, idx]
        push_const(1),
        add(),                               # [h', rem, idx+1]
        swap(),                              # [h', idx+1, rem]
    )
    return seq(start_w, count_w, djb2_31_init(), rot(), repeat_loop(step), pop())


def buf_read_line(
    frame: Frame,
    buf_name: str,
    len_slot: str,
    eof_slot: str,
    eof_byte: int = 4,
) -> Widget:
    """Read one line from STDIN into `buf_name` (up to its capacity).

    Stops on '\\n' (10), EOF (-1), or `eof_byte` (default 4 = EOT / Ctrl-D).
    Ignores '\\r' (13) and drains overflow bytes past capacity until '\\n' or EOF.
    Sets `len_slot` to stored byte count and `eof_slot` to 1 iff EOF hit on empty line.
    """
    cap = frame.array_len(buf_name)

    # Keep [ch] as temporary 1 cell on top of stack during the read loop?
    # Even simpler: keep `ch` in stack top above frame (temp_depth + 1) inside while_loop!
    # Wait: use frame.temp(1) with `ch` on top:
    # cond: ch != -1 and ch != 10 and ch != eof_byte
    def _not_term() -> Widget:
        return seq(
            dup(),
            push_const(-1),
            neq(),
            swap(),
            dup(),
            push_const(10),
            neq(),
            swap(),
            push_const(eof_byte),
            neq(),
            mul(),
            mul(),
        )

    # On top of stack: [ch] (delta=1 above frame)
    store_if_room = seq(
        # Ignore '\r' (13)
        dup(),
        push_const(13),
        neq(),
        if_nonzero(
            seq(
                frame.get(len_slot, delta=1),
                push_const(cap),
                lt(),
                if_nonzero(
                    seq(
                        # [ch] -> push idx, swap -> [idx, ch] -> array_set
                        frame.get(len_slot, delta=1),
                        swap(),
                        frame.array_set(buf_name, delta=0),
                        frame.get(len_slot, delta=0),
                        push_const(1),
                        add(),
                        frame.set(len_slot, delta=0),
                    ),
                    pop(),
                ),
            ),
            pop(),
        ),
    )

    loop_cond = seq(dup(), _not_term())
    loop_body = seq(store_if_room, read_char_eof())

    # After loop, top of stack is terminating `ch` (-1, 10, or eof_byte)
    # eof_slot = 1 iff (ch != 10) and (len == 0)
    set_eof = seq(
        push_const(10),
        neq(),                                # [ch != 10]
        frame.get(len_slot, delta=1),
        not_(),                               # [ch != 10, len == 0]
        mul(),
        frame.set(eof_slot),
    )

    return seq(
        push_const(0),
        frame.set(len_slot),
        push_const(0),
        frame.set(eof_slot),
        read_char_eof(),
        while_loop(loop_cond, loop_body),
        set_eof,
    )


def buf_skip_spaces(frame: Frame, buf_name: str, pos_slot: str, end_slot: str) -> Widget:
    """Advance `pos_slot` while `pos < end` and `buf[pos]` is ASCII space or tab."""
    def cond(f: Frame) -> Widget:
        return seq(
            f.get(pos_slot),
            f.get(end_slot, delta=1),
            lt(),
            if_nonzero(
                seq(f.get(pos_slot), f.array_get(buf_name), is_space()),
                push_const(0),
            ),
        )

    def body(f: Frame) -> Widget:
        return seq(f.get(pos_slot), push_const(1), add(), f.set(pos_slot))

    return frame.while_loop(cond, body)


def buf_scan_token(
    frame: Frame,
    buf_name: str,
    pos_slot: str,
    end_slot: str,
    tok_start_slot: str,
    tok_len_slot: str,
) -> Widget:
    """Skip spaces, then scan next non-whitespace token into `(tok_start_slot, tok_len_slot)`."""
    def cond(f: Frame) -> Widget:
        return seq(
            f.get(pos_slot),
            f.get(end_slot, delta=1),
            lt(),
            if_nonzero(
                seq(f.get(pos_slot), f.array_get(buf_name), is_space(), not_()),
                push_const(0),
            ),
        )

    def body(f: Frame) -> Widget:
        return seq(f.get(pos_slot), push_const(1), add(), f.set(pos_slot))

    return seq(
        buf_skip_spaces(frame, buf_name, pos_slot, end_slot),
        frame.get(pos_slot),
        frame.set(tok_start_slot),
        frame.while_loop(cond, body),
        frame.get(pos_slot),
        frame.get(tok_start_slot, delta=1),
        sub(),
        frame.set(tok_len_slot),
    )


def buf_parse_int(frame: Frame, buf_name: str, pos_slot: str, end_slot: str) -> Widget:
    """Skip spaces and parse a signed decimal integer from `buf[pos..end)`, advancing `pos`.

    Leaves `[value]` on top of stack.
    """
    # Stack during parse: [sign, acc] (2 temps above frame -> delta=2)
    def check_sign(f: Frame) -> Widget:
        # Stack: [sign=1] (delta=1)
        has_ch = seq(f.get(pos_slot, delta=1), f.get(end_slot, delta=2), lt())
        handle_ch = seq(
            f.get(pos_slot, delta=1),
            f.array_get(buf_name, delta=1),
            dup(),
            eq_const(ord("-")),
            if_nonzero(
                seq(
                    pop(),
                    pop(),
                    push_const(-1),
                    f.get(pos_slot, delta=1),
                    push_const(1),
                    add(),
                    f.set(pos_slot, delta=1),
                ),
                seq(
                    eq_const(ord("+")),
                    if_nonzero(
                        seq(
                            f.get(pos_slot, delta=1),
                            push_const(1),
                            add(),
                            f.set(pos_slot, delta=1),
                        ),
                        empty_widget(),
                    ),
                ),
            ),
        )
        return seq(has_ch, if_nonzero(handle_ch, empty_widget()))

    # While pos < end and is_digit(buf[pos]): acc = acc*10 + (ch-'0'); pos += 1
    # Stack: [sign, acc] (delta=2)
    digit_cond = seq(
        frame.get(pos_slot, delta=2),
        frame.get(end_slot, delta=3),
        lt(),
        if_nonzero(
            seq(frame.get(pos_slot, delta=2), frame.array_get(buf_name, delta=2), is_digit()),
            push_const(0),
        ),
    )
    digit_body = seq(
        push_const(10),
        mul(),
        frame.get(pos_slot, delta=2),
        frame.array_get(buf_name, delta=2),
        push_const(ord("0")),
        sub(),
        add(),
        frame.get(pos_slot, delta=2),
        push_const(1),
        add(),
        frame.set(pos_slot, delta=2),
    )

    return seq(
        buf_skip_spaces(frame, buf_name, pos_slot, end_slot),
        push_const(1),
        check_sign(frame),
        push_const(0),
        while_loop(digit_cond, digit_body),
        mul(),
    )
