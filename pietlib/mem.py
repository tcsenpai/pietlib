"""Compile-time named stack frames (`Frame`) and O(1)-size dynamic stack arrays."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Callable, Iterator, Sequence

from .bits import u32
from .core import Widget, empty_widget, ops_widget, seq
from .flow import if_nonzero as _if_nonzero
from .flow import repeat_loop as _repeat_loop
from .flow import switch_case as _switch_case
from .flow import while_loop as _while_loop
from .stack import add, drop_n, dup, greater, pick, poke, pop, push_const, roll, sub, swap, unrot


def alloc_zeros(count: int) -> Widget:
    """Push `count` zeros onto the stack in O(1) codel width for large `count`."""
    if count < 0:
        raise ValueError("count must be >= 0")
    if count == 0:
        return empty_widget()
    if count <= 8:
        return seq(*(push_const(0) for _ in range(count)))
    # Stack: [rem] -> while rem > 0: [rem-1, 0] -> swap -> [0, rem-1]
    cond = seq(dup(), push_const(0), greater())
    body = seq(push_const(1), sub(), push_const(0), swap())
    return seq(push_const(count), _while_loop(cond, body), pop())


def _drop_compact(count: int) -> Widget:
    """Drop `count` items using O(1) codel loop for large frames."""
    if count <= 16:
        return drop_n(count)
    cond = seq(dup(), push_const(0), greater())
    body = seq(push_const(1), sub(), swap(), pop())
    return seq(push_const(count), _while_loop(cond, body), pop())


class Frame:
    """Compile-time stack-layout tracker emitting fused pick/poke/roll widgets.

    Tracks named scalar slots and named fixed-size arrays from bottom to top (`slots[0]`
    is deepest, `slots[-1]` is top of the frame) plus any temporary values currently
    sitting above the frame (`temp_depth`). Zero runtime metadata is emitted.
    """

    def __init__(
        self,
        slots: Sequence[str] = (),
        temp_depth: int = 0,
        arrays: dict[str, tuple[int, int]] | None = None,
    ) -> None:
        if len(set(slots)) != len(slots):
            raise ValueError("Frame slot names must be unique")
        if temp_depth < 0:
            raise ValueError("temp_depth must be >= 0")
        self._slots: list[str] = list(slots)
        self._temp_depth: int = temp_depth
        self._arrays: dict[str, tuple[int, int]] = dict(arrays) if arrays else {}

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
        return Frame(slots=self._slots, temp_depth=self._temp_depth, arrays=self._arrays)

    def shifted(self, delta: int) -> Frame:
        """Return an immutable view shifted by `delta` extra values on top of the stack."""
        return Frame(
            slots=self._slots,
            temp_depth=self._temp_depth + delta,
            arrays=self._arrays,
        )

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

    def alloc_array(self, name: str, length: int) -> Widget:
        """Allocate a zero-initialized fixed-size array of `length` cells in this Frame."""
        if self._temp_depth != 0:
            raise RuntimeError("Cannot alloc_array() while temp_depth != 0")
        if length < 1:
            raise ValueError("Array length must be >= 1")
        if name in self._arrays or name in self._slots:
            raise ValueError(f"Duplicate frame array/slot name: {name!r}")
        base_idx = len(self._slots)
        for i in range(length):
            self._slots.append(f"__arr:{name}:{i}")
        self._arrays[name] = (base_idx, length)
        return alloc_zeros(length)

    def array_len(self, name: str) -> int:
        """Return the compile-time length of named array `name`."""
        try:
            return self._arrays[name][1]
        except KeyError as exc:
            raise KeyError(f"Unknown frame array: {name!r}") from exc

    def array_offset(self, name: str, delta: int = 0) -> int:
        """Return number of stack cells sitting above named array `name`."""
        try:
            base_idx, length = self._arrays[name]
        except KeyError as exc:
            raise KeyError(f"Unknown frame array: {name!r}") from exc
        return (len(self._slots) - (base_idx + length)) + self._temp_depth + delta

    def array_get(self, name: str, delta: int = 0, unsigned32: bool = False) -> Widget:
        """Dynamic read from named array `name`: `[..., idx] -> [..., arr[idx]]`."""
        length = self.array_len(name)
        offset = self.array_offset(name, delta=delta)
        return array_get(length, offset=offset, unsigned32=unsigned32)

    def array_set(self, name: str, delta: int = 0) -> Widget:
        """Dynamic write into named array `name`: `[..., idx, val] -> [...]`."""
        length = self.array_len(name)
        offset = self.array_offset(name, delta=delta)
        return array_set(length, offset=offset)

    def array_get_const(
        self,
        name: str,
        idx: int,
        delta: int = 0,
        unsigned32: bool = False,
    ) -> Widget:
        """Constant-index read from named array `name`: `[...] -> [..., arr[idx]]`."""
        length = self.array_len(name)
        if not (0 <= idx < length):
            raise IndexError(f"Array index {idx} out of range for {name!r} (len={length})")
        w = pick(self.depth(f"__arr:{name}:{idx}", delta=delta))
        return seq(w, u32()) if unsigned32 else w

    def array_set_const(self, name: str, idx: int, delta: int = 0) -> Widget:
        """Constant-index write into named array `name`: `[..., val] -> [...]`."""
        length = self.array_len(name)
        if not (0 <= idx < length):
            raise IndexError(f"Array index {idx} out of range for {name!r} (len={length})")
        return poke(self.depth(f"__arr:{name}:{idx}", delta=delta))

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
        self._arrays = dict(f_then._arrays)
        return _if_nonzero(w_then, w_else)

    def switch_case(
        self,
        cases: Sequence[tuple[int, Callable[[Frame], Widget]]],
        default_fn: Callable[[Frame], Widget] | None = None,
    ) -> Widget:
        """Multi-way dispatch consuming top value; asserts all branches preserve frame layout."""
        built: list[tuple[int, Widget]] = []
        for val, fn in cases:
            f_case = self.clone()
            w_case = fn(f_case)
            if f_case.slots != self.slots or f_case.temp_depth != self.temp_depth:
                raise RuntimeError(f"switch_case branch {val!r} must preserve Frame slot layout")
            built.append((val, w_case))
        w_def = empty_widget()
        if default_fn is not None:
            f_def = self.clone()
            w_def = default_fn(f_def)
            if f_def.slots != self.slots or f_def.temp_depth != self.temp_depth:
                raise RuntimeError("switch_case default branch must preserve Frame slot layout")
        return _switch_case(built, w_def)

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
            self._arrays.clear()
            return _drop_compact(n)

        # Push copies of kept slots in order, roll old frame above them, and drop old frame
        parts: list[Widget] = []
        for offset, k in enumerate(keep):
            parts.append(self.get(k, delta=offset))
        k_len = len(keep)
        parts.append(roll(n + k_len, k_len))
        parts.append(_drop_compact(n))
        self._slots = list(keep)
        self._arrays.clear()
        return seq(*parts)


def array_get(length: int, offset: int = 0, unsigned32: bool = False) -> Widget:
    """Dynamic array read: `[a0, ..., a_{n-1}, <offset cells>, idx] -> [..., a_idx]`.

    Valid for `0 <= idx < length` and `offset >= 0`. Compiles to O(1) codel width (~25 codels)
    and runs in O(n + offset) shifts using negative pull-roll `roll(d+1, -1)`.
    """
    if length < 1:
        raise ValueError("array length must be >= 1")
    if offset < 0:
        raise ValueError("array offset must be >= 0")
    span = length + offset
    w = seq(
        push_const(span),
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


def array_set(length: int, offset: int = 0) -> Widget:
    """Dynamic array write: `[a0, ..., a_{n-1}, <offset cells>, idx, val] -> [..., val, ...]`.

    Valid for `0 <= idx < length` and `offset >= 0`. Compiles to O(1) codel width (~23 codels)
    and runs in O(n + offset) shifts using `roll(d+2, -1)` + `pop` + `roll(d, 1)`.
    """
    if length < 1:
        raise ValueError("array length must be >= 1")
    if offset < 0:
        raise ValueError("array offset must be >= 0")
    span = length + offset
    return seq(
        swap(),
        push_const(span),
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
