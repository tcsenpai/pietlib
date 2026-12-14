"""Compile-time named stack frames (`Frame`) and O(1)-size dynamic stack arrays."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Callable, Iterator, Sequence

from .bits import u32
from .core import Widget, empty_widget, ops_widget, seq
from .flow import if_nonzero as _if_nonzero
from .flow import repeat_loop as _repeat_loop
from .flow import while_loop as _while_loop
from .stack import add, drop_n, dup, pick, poke, pop, push_const, push_const_ops, roll, sub, swap, unrot


class Frame:
    """Compile-time stack-layout tracker emitting fused pick/poke/roll widgets.

    Tracks named local variables from bottom to top (`slots[0]` is deepest, `slots[-1]` is top
    of the frame) plus any temporary values currently sitting above the frame (`temp_depth`).
    Zero runtime metadata is emitted.
    """

    def __init__(self, slots: Sequence[str] = (), temp_depth: int = 0) -> None:
        if len(set(slots)) != len(slots):
            raise ValueError("Frame slot names must be unique")
        if temp_depth < 0:
            raise ValueError("temp_depth must be >= 0")
        self._slots: list[str] = list(slots)
        self._temp_depth: int = temp_depth

    @classmethod
    def from_stack(cls, *names: str) -> Frame:
        """Bind existing values already on the Piet stack (bottom -> top)."""
        return cls(slots=names, temp_depth=0)

    @property
    def slots(self) -> tuple[str, ...]:
        return tuple(self._slots)

    @property
    def temp_depth(self) -> int:
        return self._temp_depth

    def clone(self) -> Frame:
        return Frame(slots=self._slots, temp_depth=self._temp_depth)

    def shifted(self, delta: int) -> Frame:
        """Return an immutable view shifted by `delta` extra values on top of the stack."""
        return Frame(slots=self._slots, temp_depth=self._temp_depth + delta)

    @contextmanager
    def temp(self, n: int = 1) -> Iterator[Frame]:
        """Context manager temporarily accounting for `n` values pushed above the frame."""
        if self._temp_depth + n < 0:
            raise ValueError("temp_depth cannot become negative")
        self._temp_depth += n
        try:
            yield self
        finally:
            self._temp_depth -= n

    def depth(self, name: str, delta: int = 0) -> int:
        """Return 1-based stack depth of `name` from current stack top."""
        try:
            idx = self._slots.index(name)
        except ValueError as exc:
            raise KeyError(f"Unknown frame slot: {name!r}") from exc
        return (len(self._slots) - idx) + self._temp_depth + delta

    def alloc(self, name: str, init_w: Widget | None = None) -> Widget:
        """Allocate a new named slot on top of the frame (requires temp_depth == 0)."""
        if self._temp_depth != 0:
            raise RuntimeError("Cannot alloc() while temp_depth != 0")
        if name in self._slots:
            raise ValueError(f"Duplicate frame slot: {name!r}")
        self._slots.append(name)
        return init_w if init_w is not None else push_const(0)

    def alloc_const(self, name: str, val: int = 0) -> Widget:
        """Allocate a new named slot initialized to constant `val`."""
        return self.alloc(name, push_const(val))

    def get(self, name: str, delta: int = 0, unsigned32: bool = False) -> Widget:
        """Push a copy of slot `name` onto the top of the stack."""
        w = pick(self.depth(name, delta=delta))
        return seq(w, u32()) if unsigned32 else w

    def set(self, name: str, delta: int = 0) -> Widget:
        """Pop the top value and store it into slot `name`."""
        return poke(self.depth(name, delta=delta))

    def if_nonzero(
        self,
        then_fn: Callable[[Frame], Widget],
        else_fn: Callable[[Frame], Widget] | None = None,
    ) -> Widget:
        """Branch consuming a condition value on top of stack; asserts matching frame layouts."""
        f_then = self.clone()
        w_then = then_fn(f_then)
        f_else = self.clone()
        w_else = else_fn(f_else) if else_fn is not None else empty_widget()
        if f_then.slots != f_else.slots or f_then.temp_depth != f_else.temp_depth:
            raise RuntimeError(
                f"Frame layout mismatch across branches: then={f_then.slots}/{f_then.temp_depth} "
                f"vs else={f_else.slots}/{f_else.temp_depth}"
            )
        self._slots = list(f_then._slots)
        self._temp_depth = f_then._temp_depth
        return _if_nonzero(w_then, w_else)

    def while_loop(
        self,
        cond_fn: Callable[[Frame], Widget],
        body_fn: Callable[[Frame], Widget],
    ) -> Widget:
        """While loop preserving frame layout across iterations."""
        f_cond = self.clone()
        w_cond = cond_fn(f_cond)
        if f_cond.slots != self.slots or f_cond.temp_depth != self.temp_depth:
            raise RuntimeError("while_loop condition must preserve Frame slot layout")
        f_body = self.clone()
        w_body = body_fn(f_body)
        if f_body.slots != self.slots or f_body.temp_depth != self.temp_depth:
            raise RuntimeError("while_loop body must preserve Frame slot layout")
        return _while_loop(w_cond, w_body)

    def repeat_loop(self, body_fn: Callable[[Frame], Widget]) -> Widget:
        """Repeat loop popping count on top of stack; auto-shifts frame by +1 for loop counter."""
        f_body = self.shifted(1)
        w_body = body_fn(f_body)
        if f_body.slots != self.slots or f_body.temp_depth != self._temp_depth + 1:
            raise RuntimeError("repeat_loop body must preserve Frame slot layout")
        return _repeat_loop(w_body)

    def cleanup(self, keep: Sequence[str] = ()) -> Widget:
        """Discard all frame slots except `keep` (left on stack bottom -> top in `keep` order)."""
        if self._temp_depth != 0:
            raise RuntimeError("Cannot cleanup() while temp_depth != 0")
        for k in keep:
            if k not in self._slots:
                raise KeyError(f"Unknown frame slot in keep: {k!r}")
        if len(set(keep)) != len(keep):
            raise ValueError("Duplicate slot in keep")

        n = len(self._slots)
        if not keep:
            self._slots.clear()
            return drop_n(n)

        # Push copies of kept slots in order, roll old frame above them, and drop old frame
        parts: list[Widget] = []
        for offset, k in enumerate(keep):
            parts.append(self.get(k, delta=offset))
        k_len = len(keep)
        parts.append(roll(n + k_len, k_len))
        parts.append(drop_n(n))
        self._slots = list(keep)
        return seq(*parts)


def array_get(length: int, unsigned32: bool = False) -> Widget:
    """Dynamic array read: `[a0, ..., a_{n-1}, idx] -> [a0, ..., a_{n-1}, a_idx]`.

    Valid for `0 <= idx < length`. Compiles to O(1) codel width (~25 codels) and runs in O(n)
    shifts using negative pull-roll `roll(d+1, -1)`.
    """
    if length < 1:
        raise ValueError("array length must be >= 1")
    # d = length - idx (1..length)
    # 1. [a0..a_{n-1}, idx] -> push n, swap, sub -> [a0..a_{n-1}, d]
    # 2. dup, push 1, add, push -1, roll -> [a0..a_{idx-1}, a_{idx+1}..a_{n-1}, d, a_idx]
    # 3. dup, unrot -> [..., a_idx, a_idx, d]
    # 4. push 1, add, push 1, roll -> [a0..a_{n-1}, a_idx]
    w = seq(
        push_const(length),
        swap(),
        sub(),
        dup(),
        push_const(1),
        add(),
        push_const(-1),
        ops_widget([("roll", None)]),
        dup(),
        unrot(),
        push_const(1),
        add(),
        push_const(1),
        ops_widget([("roll", None)]),
    )
    return seq(w, u32()) if unsigned32 else w


def array_set(length: int) -> Widget:
    """Dynamic array write: `[a0, ..., a_{n-1}, idx, val] -> [a0, ..., val, ..., a_{n-1}]`.

    Valid for `0 <= idx < length`. Compiles to O(1) codel width (~23 codels) and runs in O(n)
    shifts using `roll(d+2, -1)` + `pop` + `roll(d, 1)`.
    """
    if length < 1:
        raise ValueError("array length must be >= 1")
    # 1. [a0..a_{n-1}, idx, val] -> swap, push n, swap, sub -> [a0..a_{n-1}, val, d]
    # 2. dup, push 2, add, push -1, roll -> [a0..a_{idx-1}, a_{idx+1}..a_{n-1}, val, d, a_idx]
    # 3. pop -> [a0..a_{idx-1}, a_{idx+1}..a_{n-1}, val, d]
    # 4. push 1, roll -> [a0..a_{idx-1}, val, a_{idx+1}..a_{n-1}]
    return seq(
        swap(),
        push_const(length),
        swap(),
        sub(),
        dup(),
        push_const(2),
        add(),
        push_const(-1),
        ops_widget([("roll", None)]),
        pop(),
        push_const(1),
        ops_widget([("roll", None)]),
    )
