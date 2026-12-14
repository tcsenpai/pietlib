"""Core Piet palette, lossless PNG emitter, and composable 2D Widget layout engine."""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

RGB = tuple[int, int, int]
ColorIdx = tuple[int, int]  # (hue 0..5, lightness 0..2)

WHITE: RGB = (0xFF, 0xFF, 0xFF)
BLACK: RGB = (0x00, 0x00, 0x00)

# Canonical 18 chromatic Piet colors: PALETTE[hue][lightness]
# hue: 0=red, 1=yellow, 2=green, 3=cyan, 4=blue, 5=magenta
# lightness: 0=light, 1=normal, 2=dark
PALETTE: tuple[tuple[RGB, RGB, RGB], ...] = (
    ((0xFF, 0xC0, 0xC0), (0xFF, 0x00, 0x00), (0xC0, 0x00, 0x00)),  # 0: red
    ((0xFF, 0xFF, 0xC0), (0xFF, 0xFF, 0x00), (0xC0, 0xC0, 0x00)),  # 1: yellow
    ((0xC0, 0xFF, 0xC0), (0x00, 0xFF, 0x00), (0x00, 0xC0, 0x00)),  # 2: green
    ((0xC0, 0xFF, 0xFF), (0x00, 0xFF, 0xFF), (0x00, 0xC0, 0xC0)),  # 3: cyan
    ((0xC0, 0xC0, 0xFF), (0x00, 0x00, 0xFF), (0x00, 0x00, 0xC0)),  # 4: blue
    ((0xFF, 0xC0, 0xFF), (0xFF, 0x00, 0xFF), (0xC0, 0x00, 0xC0)),  # 5: magenta
)

# Command transition table: op_name -> (delta_hue, delta_lightness)
COMMANDS: dict[str, tuple[int, int]] = {
    "push": (0, 1),
    "pop": (0, 2),
    "add": (1, 0),
    "sub": (1, 1),
    "mul": (1, 2),
    "div": (2, 0),
    "mod": (2, 1),
    "not": (2, 2),
    "greater": (3, 0),
    "pointer": (3, 1),
    "switch": (3, 2),
    "dup": (4, 0),
    "roll": (4, 1),
    "in_num": (4, 2),
    "in_char": (5, 0),
    "out_num": (5, 1),
    "out_char": (5, 2),
}

Op = tuple[str, int | None]


def rgb_of(color: ColorIdx) -> RGB:
    return PALETTE[color[0]][color[1]]


def next_color(color: ColorIdx, cmd: str) -> ColorIdx:
    dh, dl = COMMANDS[cmd]
    return ((color[0] + dh) % 6, (color[1] + dl) % 3)


def make_grid(width: int, height: int, fill: RGB = WHITE) -> list[list[RGB]]:
    return [[fill] * width for _ in range(height)]


@dataclass(frozen=True)
class Widget:
    """Isolated rectangular 2D Piet gadget.

    Port invariant:
    - Entry at (0, entry_y) heading DP = right (always WHITE lead-in).
    - Exit at (width - 1, exit_y) heading DP = right (always WHITE lead-out, except Halt).
    - Chromatic blocks along horizontal lanes have exit-edge height 1 (CC-invariant).
    - If `ops` is set (pure linear non-branching op stream), adjacent linear widgets
      in `seq()` fuse into a single compact chromatic strip with no white gaps.
    """

    grid: list[list[RGB]]
    entry_y: int
    exit_y: int
    ops: tuple[Op, ...] | None = None

    @property
    def height(self) -> int:
        return len(self.grid)

    @property
    def width(self) -> int:
        return len(self.grid[0]) if self.grid else 0

    def blit_into(self, dst: list[list[RGB]], ox: int, oy: int) -> None:
        w = self.width
        for y, row in enumerate(self.grid):
            dst[oy + y][ox : ox + w] = row


def empty_widget() -> Widget:
    return Widget(grid=[[WHITE]], entry_y=0, exit_y=0, ops=())


_NON_FUSABLE_CMDS = frozenset({"pointer", "switch"})


def ops_widget(ops: Sequence[Op], start_color: ColorIdx = (0, 1)) -> Widget:
    """Compile a linear sequence of Piet ops into a 1-codel-tall horizontal Widget."""
    if not ops:
        return empty_widget()

    row: list[RGB] = [WHITE]  # Lead-in white port
    cur = start_color
    fusable = True

    for cmd, arg in ops:
        if cmd in _NON_FUSABLE_CMDS:
            fusable = False
        if cmd == "push":
            if arg is None or arg < 1:
                raise ValueError(f"push requires positive integer area, got {arg}")
            width = arg
        else:
            width = 1
        c_rgb = rgb_of(cur)
        row.extend([c_rgb] * width)
        cur = next_color(cur, cmd)

    # Final landing block so the last command executes on entry to it
    row.append(rgb_of(cur))
    row.append(WHITE)  # Lead-out white port
    return Widget(grid=[row], entry_y=0, exit_y=0, ops=tuple(ops) if fusable else None)


def seq(*widgets: Widget) -> Widget:
    """Sequentially compose widgets left-to-right, fusing adjacent linear op widgets."""
    flat = [w for w in widgets if w is not None]
    if not flat:
        return empty_widget()

    # Fuse runs of consecutive pure-linear widgets (w.ops is not None) into one ops_widget
    fused: list[Widget] = []
    op_buf: list[Op] = []
    has_linear = False

    def flush_ops() -> None:
        nonlocal has_linear
        if has_linear:
            fused.append(ops_widget(op_buf))
            op_buf.clear()
            has_linear = False

    for w in flat:
        if w.ops is not None:
            op_buf.extend(w.ops)
            has_linear = True
        else:
            flush_ops()
            fused.append(w)
    flush_ops()

    if not fused:
        return empty_widget()
    acc = fused[0]
    for nxt in fused[1:]:
        acc = _seq_two(acc, nxt)
    return acc


def _seq_two(w1: Widget, w2: Widget) -> Widget:
    # Align w1.exit_y and w2.entry_y on the same row.
    # Because w1 ends with WHITE at (w1.width-1, exit_y) and w2 starts with WHITE at
    # (0, entry_y), placing w2 at x = w1.width connects them cleanly with a 2-codel
    # white bridge; however, other rows of w1 and w2 might have chromatic pixels at
    # x = w1.width - 1 and x = 0, so insert 1 full WHITE separator column for total safety.
    y_align = max(w1.exit_y, w2.entry_y)
    oy1 = y_align - w1.exit_y
    oy2 = y_align - w2.entry_y
    total_h = max(oy1 + w1.height, oy2 + w2.height)
    total_w = w1.width + 1 + w2.width

    grid = make_grid(total_w, total_h, WHITE)
    w1.blit_into(grid, 0, oy1)
    w2.blit_into(grid, w1.width + 1, oy2)

    return Widget(
        grid=grid,
        entry_y=oy1 + w1.entry_y,
        exit_y=oy2 + w2.exit_y,
    )


def stack_rows(rows: Sequence[Widget]) -> Widget:
    """Connect multiple horizontal row-widgets vertically using clockwise white corridors.

    Turns a wide linear program into a compact rectangular Mondrian painting without
    adding any runtime instructions.
    """
    items = [r for r in rows if r is not None]
    if not items:
        return empty_widget()
    if len(items) == 1:
        return items[0]

    # Layout columns:
    #   x = 0: left wall '#' for return corridor turns (left -> up)
    #   x = 1: vertical white lane going UP to next row's entry_y, with '#' at (1, next_entry_y - 1)
    #   x = 2 .. 2 + max_w - 1: row widgets (each padded to start at x = 2)
    #   x = right_lane = 2 + max_w: vertical white lane going DOWN from prev row's exit_y
    #   x = right_wall = 2 + max_w + 1: right wall '#' for (right -> down) turn
    #
    # Between row[i] and row[i+1]:
    #   row[i] exits right at (right_lane, exit_y_i), hits '#' at (right_wall, exit_y_i) -> DP = down
    #   slides down column right_lane to y_under (strictly below row[i+1]!), hits '#' at (right_lane, y_under + 1) -> DP = left
    #   slides left along y_under to x = 1, hits '#' at (0, y_under) -> DP = up
    #   slides up column x = 1 to entry_y_{i+1}, hits '#' at (1, entry_y_{i+1} - 1) -> DP = right
    #   slides right into row[i+1] at (2, entry_y_{i+1})!
    #
    # Wait: if row[i+1] slides DOWN along right_lane too, could row[i]'s '#' at (right_lane, y_under_i + 1)
    # block row[i+1]? Only if they share the SAME right_lane column!
    # SOLUTION: Give each transition i -> i+1 its OWN dedicated right_lane column (or better:
    # slide down ONLY to the gap BETWEEN row[i] and row[i+1]?! Wait: going from gap UP to row[i+1]
    # requires going below row[i+1], OR wait: let's check!).
    #
    # CHECK: In row[i] -> row[i+1], row[i] is ABOVE row[i+1].
    # If we put y_gap BETWEEN row[i] and row[i+1]:
    #   row[i] exits right -> hits '#' -> turns DOWN -> slides down to y_gap -> hits '#' -> turns LEFT
    #   -> slides left along y_gap to x = 1 -> hits '#' -> turns UP... oh, UP goes back up, not down!
    # To go DOWN at the left margin from y_gap to row[i+1], we just bounce CW 3 times? No,
    # going to y_under_i (below row[i+1]) works with ZERO conflict if we compose PAIRWISE
    # or allocate right_lane_i = 2 + max_w + (len(items) - 2 - i) * 2 (outermost first, or
    # simply chain `_wrap_pair` or give each row its own right column!).
    # Even simpler: check what happens if right_lane is at `x_r = 2 + max_w + 2 * i`!
    # Wait: row[0] exits at x_r_0 = 2 + max_w, goes DOWN to y_under_0 (below row[1]).
    # Row[1] exits right PAST x_r_0? Wait: row[0]'s '#' wall is at (x_r_0 + 1, exit_y_0), which is at
    # y = exit_y_0 (ABOVE row[1]!), and row[0]'s bottom '#' is at (x_r_0, y_under_0 + 1) (BELOW row[1]!).
    # Neither '#' is on row[1]'s exit_y_1!!
    # Check x = 1 (left column): row[0] uses '#' at (1, entry_y_1 - 1) and (0, y_under_0).
    # Row[1] enters at (2, entry_y_1), slides left at y_under_1 (BELOW row[2]!), goes UP x = 1 to entry_y_2,
    # hitting '#' at (1, entry_y_2 - 1) (BELOW row[1]!)!
    # NOTHING COLLIDES AT ALL EXCEPT THE SINGLE BOTTOM '#' AT (x_r, y_under_0 + 1) IF ROW 1 USED THE SAME x_r!
    # So using x_r_0 = 2 + max_w (innermost), x_r_1 = 2 + max_w + 2 (next out), ...
    # WAIT: if row[i] uses x_r_i = 2 + max_w + 2 * i:
    #   - row[i]'s wall '#' is at (x_r_i + 1, exit_y_i) -> only at y = exit_y_i.
    #   - row[i]'s bottom '#' is at (x_r_i, y_under_i + 1) -> ONLY in column x_r_i!
    #   - row[i+1] uses x_r_{i+1} = x_r_i + 2 -> completely clear column!!
    #   - On the left, ALL rows share x = 1 cleanly because y_under_0 < entry_y_2 - 1 < y_under_1 ...
    #     WAIT: verify y ordering!
    #     row[0] top..bot
    #     row[1] top..bot (with 1 blank row above for (1, entry_y_1 - 1) = '#')
    #     y_under_0 (row 0 -> 1 leftward corridor)
    #     y_under_0 + 1 (bottom '#' for row 0 -> 1)
    #     row[2] top..bot (with 1 blank row above for (1, entry_y_2 - 1) = '#')
    #     y_under_1 (row 1 -> 2 leftward corridor)
    #     y_under_1 + 1 (bottom '#' for row 1 -> 2)
    #     ...
    #     CHECK THAT!!
    #     - row[0] -> row[1]: goes down x_r_0 to y_under_0, left to x=1, UP x=1 to entry_y_1 (stops at (1, entry_y_1 - 1) = '#').
    #     - row[1] -> row[2]: goes right across x_r_0 (all white at exit_y_1!) to x_r_1, down x_r_1 to y_under_1,
    #       left to x=1, UP x=1 to entry_y_2 (stops at (1, entry_y_2 - 1) = '#').
    #       Does it ever hit (1, entry_y_1 - 1)? NO, that's ABOVE row[1]!
    #     - Last row exits straight RIGHT past all x_r_i (all white at exit_y_last!) to the right edge!
    #     - Wait: does row[0]'s entry (at y = entry_y_0) pass clean from x = 0 -> x = 2? YES!
    #       Because row[0] has NO '#' at (1, entry_y_0)!
    #     CHECK ONE MORE THING: In row[i] -> row[i+1], when sliding UP x=1 from y_under_i to entry_y_{i+1},
    #     we pass through row[i+1]'s left margin at x=1, which is purely WHITE!
    #     Wait: what if row[i+1].entry_y == 0? Since we put a 1-row gap above row[i+1], entry_y_{i+1} - 1 is
    #     ALWAYS in the blank gap row above row[i+1], NEVER colliding with row[i] or y_under_{i-1}!

    n = len(items)
    max_w = max(r.width for r in items)

    # Compute y placement of each row and each y_under corridor
    row_oy: list[int] = []
    y_under: list[int] = []  # y_under[i] is below row[i+1], for i in 0..n-2

    cur_y = 0
    for i, r in enumerate(items):
        if i > 0:
            # Ensure at least 1 clear row above row[i]'s entry_y for '#' at (1, entry_y_i - 1)
            cur_y += 1
        row_oy.append(cur_y)
        cur_y += r.height
        if i > 0:
            # Corridor for transition (i-1) -> i runs below row[i]
            y_under.append(cur_y)
            cur_y += 2  # 1 row for leftward white corridor + 1 row for '#' stop below it

    total_h = cur_y
    # Right columns: for each i in 0..n-2, lane at 2 + max_w + 2*i, wall at +1
    # Plus 1 final white column at the very right edge for clean exit
    total_w = 2 + max_w + 2 * (n - 1) + 1

    grid = make_grid(total_w, total_h, WHITE)

    # Blit all row widgets at x = 2
    for i, r in enumerate(items):
        r.blit_into(grid, 2, row_oy[i])

    # Wire each transition i -> i+1
    for i in range(n - 1):
        exit_y_i = row_oy[i] + items[i].exit_y
        entry_y_next = row_oy[i + 1] + items[i + 1].entry_y
        yu = y_under[i]
        xr = 2 + max_w + 2 * i

        # 1. Right wall at (xr + 1, exit_y_i): right -> down
        grid[exit_y_i][xr + 1] = BLACK
        # 2. Bottom wall at (xr, yu + 1): down -> left
        grid[yu + 1][xr] = BLACK
        # 3. Left wall at (0, yu): left -> up
        grid[yu][0] = BLACK
        # 4. Top wall at (1, entry_y_next - 1): up -> right into items[i+1]
        grid[entry_y_next - 1][1] = BLACK

    return Widget(
        grid=grid,
        entry_y=row_oy[0] + items[0].entry_y,
        exit_y=row_oy[-1] + items[-1].exit_y,
    )


def wrap_ops(ops: Sequence[Op], max_row_width: int = 400) -> Widget:
    """Compile a long linear op stream into a compact multi-row rectangle via `stack_rows`.

    Prevents large lookup tables (like SHA-256 K[0..63] or AES S-box) from creating
    ultra-wide 20,000-codel strips.
    """
    if not ops:
        return empty_widget()

    chunks: list[list[Op]] = []
    cur: list[Op] = []
    cur_w = 3  # lead-in W + landing + lead-out W

    for op in ops:
        w = op[1] if (op[0] == "push" and op[1] is not None) else 1
        if cur and cur_w + w > max_row_width:
            chunks.append(cur)
            cur = [op]
            cur_w = 3 + w
        else:
            cur.append(op)
            cur_w += w

    if cur:
        chunks.append(cur)

    if len(chunks) == 1:
        return ops_widget(chunks[0])
    return stack_rows([ops_widget(c) for c in chunks])


def wrap_widgets(widgets: Sequence[Widget], max_row_width: int = 72) -> Widget:
    """Pack a sequence of widgets into rows up to `max_row_width`, then stack rows vertically."""
    items = [w for w in widgets if w is not None]
    if not items:
        return empty_widget()

    rows: list[Widget] = []
    cur_row: list[Widget] = []
    cur_w = 0

    for w in items:
        added = w.width + (1 if cur_row else 0)
        if cur_row and cur_w + added > max_row_width:
            rows.append(seq(*cur_row))
            cur_row = [w]
            cur_w = w.width
        else:
            cur_row.append(w)
            cur_w += added

    if cur_row:
        rows.append(seq(*cur_row))

    return stack_rows(rows)


def halt_widget(color: ColorIdx = (0, 1)) -> Widget:
    """Canonical minimal 3-codel chromatic halting trap (all 8 DP/CC exits hit BLACK).

    Layout (width 4, height 5, entry_y = 2):
      W  W  #  W
      W  #  X  #
      W  W  X  #   <-- entered from left at (0,2)->(1,2) into middle codel (2,2)
      W  #  X  #
      W  W  #  W
    """
    x = rgb_of(color)
    grid = [
        [WHITE, WHITE, BLACK, WHITE],
        [WHITE, BLACK, x, BLACK],
        [WHITE, WHITE, x, BLACK],
        [WHITE, BLACK, x, BLACK],
        [WHITE, WHITE, BLACK, WHITE],
    ]
    return Widget(grid=grid, entry_y=2, exit_y=2)


def finalize_program(body: Widget, start_color: ColorIdx = (0, 1)) -> list[list[RGB]]:
    """Attach a guaranteed chromatic (0, 0) entry point and terminal Halt gadget."""
    full = seq(body, halt_widget(start_color))
    s_rgb = rgb_of(start_color)

    if full.entry_y == 0:
        # Direct horizontal start: (0,0) = start_color, (1,0) = WHITE -> body at x = 2
        w = full.width + 2
        h = full.height
        grid = make_grid(w, h, WHITE)
        grid[0][0] = s_rgb
        full.blit_into(grid, 2, 0)
        return grid

    # Ensure entry_y >= 2 so the top turn '#' at (1, entry_y - 1) never sits on row 0
    pad_top = 1 if full.entry_y == 1 else 0
    ey = full.entry_y + pad_top
    h = max(full.height + pad_top, ey + 3)
    w = full.width + 4

    grid = make_grid(w, h, WHITE)
    full.blit_into(grid, 4, pad_top)

    # Pure-white clockwise spiral from chromatic (0,0) into (4, ey) heading DP = right:
    # (0,0)=start -> right -> (2,0) hits #(3,0) -> down -> (2, ey+1) hits #(2, ey+2) ->
    # left -> (1, ey+1) hits #(0, ey+1) -> up -> (1, ey) hits #(1, ey-1) -> right -> (4, ey)
    grid[0][0] = s_rgb
    grid[0][3] = BLACK
    grid[ey + 2][2] = BLACK
    grid[ey + 1][0] = BLACK
    grid[ey - 1][1] = BLACK

    return grid


def write_png(grid: Sequence[Sequence[RGB]], path: str | Path, codel_size: int = 1) -> None:
    """Write a lossless 24-bit RGB PNG using Python stdlib only (no external deps)."""
    if codel_size < 1:
        raise ValueError("codel_size must be >= 1")
    h = len(grid)
    w = len(grid[0]) if h else 0
    pw = w * codel_size
    ph = h * codel_size

    raw = bytearray()
    if codel_size == 1:
        for row in grid:
            raw.append(0)
            for r, g, b in row:
                raw.extend((r, g, b))
    else:
        for row in grid:
            line = bytearray(b"\x00")
            for r, g, b in row:
                line.extend(bytes((r, g, b)) * codel_size)
            raw.extend(line * codel_size)

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", pw, ph, 8, 2, 0, 0, 0)  # 8-bit RGB
    idat = zlib.compress(bytes(raw), level=9)

    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", idat)
        + chunk(b"IEND", b"")
    )
    Path(path).write_bytes(png)
