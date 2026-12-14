"""Structured, nestable 2D Piet control-flow gadgets (if/else, switch, while, repeat)."""

from __future__ import annotations

from typing import Sequence

from .core import (
    BLACK,
    WHITE,
    ColorIdx,
    Widget,
    empty_widget,
    make_grid,
    ops_widget,
    rgb_of,
    seq,
)
from .stack import dup, eq_const, pop, push_const, sub


def if_nonzero(
    then_w: Widget,
    else_w: Widget | None = None,
    junction_color: ColorIdx = (0, 1),
) -> Widget:
    """Conditional branch: pops top of stack; runs `then_w` if != 0, else `else_w`.

    Uses `not, pointer` + pure-white clockwise mirrors and a 1x1 chromatic merge junction.
    Completely CC-invariant and arbitrarily nestable.
    """
    if else_w is None:
        else_w = empty_widget()

    # Branch prefix: [W, c0(not), c1(pointer), c2(landing), W] -> width 5, ptr landing at x=3
    br = ops_widget([("not", None), ("pointer", None)], start_color=(2, 1))
    x_ptr = br.width - 2  # 3
    x_lane = br.width  # 5

    then_oy = 1  # Guarantee y_top_exit >= 1 for merge cap '#' at (x_m, y_top_exit - 1)
    y_top = then_oy + then_w.entry_y
    y_top_exit = then_oy + then_w.exit_y

    else_oy = then_oy + then_w.height + 1
    y_bot = else_oy + else_w.entry_y
    y_bot_exit = else_oy + else_w.exit_y

    lane_w = max(then_w.width, else_w.width)
    x_sep = x_lane + lane_w
    x_m = x_sep + 1

    y_clear = else_oy + else_w.height
    total_w = x_m + 4
    total_h = max(y_bot + 3, y_clear + 2)

    grid = make_grid(total_w, total_h, WHITE)

    # Blit branch prefix aligned with then_w.entry_y
    br.blit_into(grid, 0, y_top)
    then_w.blit_into(grid, x_lane, then_oy)
    else_w.blit_into(grid, x_lane, else_oy)

    # Left pure-white CW spiral turning DP=down (from x_ptr) into DP=right at y_bot:
    # down x_ptr -> #(x_ptr, y_bot+2) -> left at y_bot+1 -> #(x_ptr-2, y_bot+1) ->
    # up at x_ptr-1 -> #(x_ptr-1, y_bot-1) -> right along y_bot into else_w!
    grid[y_bot + 2][x_ptr] = BLACK
    grid[y_bot + 1][x_ptr - 2] = BLACK
    grid[y_bot - 1][x_ptr - 1] = BLACK

    # Right pure-white CW spiral turning else_w exit (DP=right at y_bot_exit) into DP=up along x_m:
    # right y_bot_exit -> #(x_m+2, y_bot_exit) -> down at x_m+1 -> #(x_m+1, y_clear+1) ->
    # left at y_clear -> #(x_m-1, y_clear) -> up along x_m into junction J at (x_m, y_top_exit)!
    grid[y_bot_exit][x_m + 2] = BLACK
    grid[y_clear + 1][x_m + 1] = BLACK
    grid[y_clear][x_m - 1] = BLACK

    # 1x1 chromatic merge junction J with '#' cap above it
    grid[y_top_exit][x_m] = rgb_of(junction_color)
    grid[y_top_exit - 1][x_m] = BLACK

    return Widget(grid=grid, entry_y=y_top, exit_y=y_top_exit)


def if_zero(then_w: Widget, else_w: Widget | None = None) -> Widget:
    """Conditional branch: pops top of stack; runs `then_w` if == 0, else `else_w`."""
    return if_nonzero(else_w if else_w is not None else empty_widget(), then_w)


def if_eq(val: int, then_w: Widget, else_w: Widget | None = None) -> Widget:
    """Pops top of stack; runs `then_w` if top == val, else `else_w`."""
    return seq(eq_const(val), if_nonzero(then_w, else_w))


def switch_case(cases: Sequence[tuple[int, Widget]], default_w: Widget | None = None) -> Widget:
    """Multi-way dispatch: pops top of stack `x`, executes matching case or `default_w`."""
    acc = seq(pop(), default_w) if default_w is not None else pop()
    for val, body in reversed(cases):
        # Stack has [x]; dup -> [x, x]; eq_const(val) -> [x, x==val]
        acc = seq(dup(), eq_const(val), if_nonzero(seq(pop(), body), acc))
    return acc


def while_loop(
    cond_w: Widget,
    body_w: Widget,
    junction_color: ColorIdx = (4, 1),
) -> Widget:
    """While loop: runs `cond_w` (pushing flag); if != 0 runs `body_w` and repeats, else exits.

    Exit branch uses `not, push 3, mul, pointer` to turn UP into a top exit corridor.
    Back-edge uses pure-white clockwise wall bounces below `body_w` (zero extra stack ops).
    """
    br = ops_widget(
        [("not", None), ("push", 3), ("mul", None), ("pointer", None)],
        start_color=(1, 1),
    )
    cond_br = seq(cond_w, br)
    inner = seq(cond_br, body_w)

    oy_inner = 3  # Rows 0 (# cap), 1 (exit corridor), 2 (clear buffer)
    x_inner = 2   # Col 0 (# left wall), col 1 (return lane & J_entry)

    y_j = oy_inner + inner.entry_y
    x_ptr = x_inner + cond_br.width - 2
    y_body_exit = oy_inner + inner.exit_y

    x_ret = x_inner + inner.width
    y_bot = oy_inner + inner.height

    total_w = x_ret + 2
    total_h = y_bot + 2

    grid = make_grid(total_w, total_h, WHITE)
    inner.blit_into(grid, x_inner, oy_inner)

    # Top exit cap at (x_ptr, 0): DP=up hits '#' -> bounces CW to DP=right along row 1
    grid[0][x_ptr] = BLACK

    # Entry / loop-rejoin 1x1 chromatic junction at (1, y_j) with '#' cap above it
    grid[y_j][1] = rgb_of(junction_color)
    grid[y_j - 1][1] = BLACK

    # Clockwise white back-edge from body_w exit back up into J_entry at (1, y_j):
    # right -> #(x_ret+1, y_body_exit) -> down x_ret -> #(x_ret, y_bot+1) ->
    # left along y_bot -> #(0, y_bot) -> up col 1 -> J_entry!
    grid[y_body_exit][x_ret + 1] = BLACK
    grid[y_bot + 1][x_ret] = BLACK
    grid[y_bot][0] = BLACK

    return Widget(grid=grid, entry_y=y_j, exit_y=1)


def repeat_loop(body_w: Widget) -> Widget:
    """Pops count `n` (>= 0) from stack and executes `body_w` exactly `n` times.

    Invariant: `body_w` MUST leave the stack depth unchanged (its net stack effect is 0)
    so the remaining loop counter stays on top of the stack between iterations.
    """
    # Stack: [..., remaining]
    # cond: dup -> [..., rem, rem]; push 0, greater? Better: dup, push 0, greater checks rem > 0!
    cond_w = seq(dup(), push_const(0), ops_widget([("greater", None)]))
    # body: decrement counter BEFORE or AFTER running body_w; decrementing BEFORE means
    # if body_w only touches values it pushes above the counter, counter stays safe underneath!
    dec_and_body = seq(push_const(1), sub(), body_w)
    # Clean up remaining counter (0) on loop exit
    return seq(while_loop(cond_w, dec_and_body), pop())
