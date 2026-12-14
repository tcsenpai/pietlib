"""Reusable Piet stack manipulation and arithmetic compile-time primitives."""

from __future__ import annotations

import math

from .core import Op, Widget, ops_widget

MAX_DIRECT_BLOCK = 12


def push_const_ops(n: int) -> list[Op]:
    """Emit compact Piet ops pushing signed integer `n` using blocks of size <= MAX_DIRECT_BLOCK."""
    if n == 0:
        return [("push", 1), ("not", None)]
    if n < 0:
        # 0 - |n|
        return [("push", 1), ("not", None)] + push_const_ops(-n) + [("sub", None)]
    if n <= MAX_DIRECT_BLOCK:
        return [("push", n)]

    a = math.isqrt(n)
    b, r = divmod(n, a)
    ops = push_const_ops(a) + push_const_ops(b) + [("mul", None)]
    if r > 0:
        ops += push_const_ops(r) + [("add", None)]
    return ops


def push_const(n: int) -> Widget:
    """Widget: [...] -> [..., n]."""
    return ops_widget(push_const_ops(n))


def op(cmd: str, arg: int | None = None) -> Widget:
    return ops_widget([(cmd, arg)])


# Basic single-op widgets
def pop() -> Widget:
    return ops_widget([("pop", None)])


def dup() -> Widget:
    return ops_widget([("dup", None)])


def add() -> Widget:
    return ops_widget([("add", None)])


def sub() -> Widget:
    return ops_widget([("sub", None)])


def mul() -> Widget:
    return ops_widget([("mul", None)])


def div() -> Widget:
    return ops_widget([("div", None)])


def mod() -> Widget:
    return ops_widget([("mod", None)])


def not_() -> Widget:
    return ops_widget([("not", None)])


def greater() -> Widget:
    return ops_widget([("greater", None)])


def roll(depth: int, num_rolls: int) -> Widget:
    """Roll top `depth` stack entries by `num_rolls` (+1 buries top `depth` deep)."""
    return ops_widget(push_const_ops(depth) + push_const_ops(num_rolls) + [("roll", None)])


# Classic Forth-style stack primitives built via roll/dup/pop
def swap() -> Widget:
    """[a, b] -> [b, a]."""
    return ops_widget([("push", 2), ("push", 1), ("roll", None)])


def rot() -> Widget:
    """Bury top under 3: [a, b, c] -> [c, a, b]."""
    return ops_widget([("push", 3), ("push", 1), ("roll", None)])


def unrot() -> Widget:
    """Pull 3rd to top: [a, b, c] -> [b, c, a]."""
    return ops_widget([("push", 3), ("push", 2), ("roll", None)])


def over() -> Widget:
    """Copy 2nd to top: [a, b] -> [a, b, a]."""
    return ops_widget(
        [
            ("push", 2), ("push", 1), ("roll", None),  # [b, a]
            ("dup", None),                              # [b, a, a]
            ("push", 3), ("push", 1), ("roll", None),  # [a, b, a]
        ]
    )


def nip() -> Widget:
    """Drop 2nd: [a, b] -> [b]."""
    return ops_widget([("push", 2), ("push", 1), ("roll", None), ("pop", None)])


def tuck() -> Widget:
    """Copy top under 2nd: [a, b] -> [b, a, b]."""
    return ops_widget([("dup", None), ("push", 3), ("push", 1), ("roll", None)])


def pick(depth: int) -> Widget:
    """Copy the item at 1-based `depth` from top of stack onto the top.

    pick(1) == dup, pick(2) == over.
    Uses roll(depth, -1) for depth >= 3 (O(d) shifts in npiet instead of O(d^2)).
    """
    if depth < 1:
        raise ValueError("pick depth must be >= 1")
    if depth == 1:
        return dup()
    if depth == 2:
        return over()
    return ops_widget(
        push_const_ops(depth)
        + push_const_ops(-1)
        + [("roll", None), ("dup", None)]
        + push_const_ops(depth + 1)
        + [("push", 1), ("roll", None)]
    )


def poke(depth: int) -> Widget:
    """Pop top value `v` and overwrite the item at 1-based `depth` below `v`.

    [x_d, ..., x_1, v] -> [v, x_{d-1}, ..., x_1].
    poke(1) replaces the item immediately beneath `v` (same as nip).
    Uses roll(depth+1, -1) for O(d) shifts in npiet.
    """
    if depth < 1:
        raise ValueError("poke depth must be >= 1")
    if depth == 1:
        return nip()
    return ops_widget(
        push_const_ops(depth + 1)
        + push_const_ops(-1)
        + [("roll", None), ("pop", None)]
        + push_const_ops(depth)
        + [("push", 1), ("roll", None)]
    )


def drop_n(n: int) -> Widget:
    """Pop and discard the top `n` items from the stack."""
    if n < 0:
        raise ValueError("drop_n count must be >= 0")
    return ops_widget([("pop", None)] * n)


def dup2() -> Widget:
    """Duplicate top pair: [a, b] -> [a, b, a, b]."""
    return ops_widget(
        [
            ("push", 2), ("push", 1), ("roll", None),
            ("dup", None),
            ("push", 3), ("push", 1), ("roll", None),
            ("push", 2), ("push", 1), ("roll", None),
            ("dup", None),
            ("push", 3), ("push", 1), ("roll", None),
        ]
    )


def swap2() -> Widget:
    """Swap top two pairs: [a, b, c, d] -> [c, d, a, b]."""
    return ops_widget([("push", 4), ("push", 2), ("roll", None)])


def reverse_n(n: int) -> Widget:
    """Reverse the top `n` items on the stack in place: [a_1, ..., a_n] -> [a_n, ..., a_1]."""
    if n < 0:
        raise ValueError("reverse_n count must be >= 0")
    ops: list[Op] = []
    for k in range(n, 1, -1):
        ops.extend(push_const_ops(k))
        ops.append(("push", 1))
        ops.append(("roll", None))
    return ops_widget(ops)


def eq_const(val: int) -> Widget:
    """[x] -> [1 if x == val else 0]."""
    return ops_widget(push_const_ops(val) + [("sub", None), ("not", None)])


def lt_const(val: int) -> Widget:
    """[x] -> [1 if x < val else 0]."""
    # val > x
    return ops_widget(push_const_ops(val) + [("push", 2), ("push", 1), ("roll", None), ("greater", None)])
