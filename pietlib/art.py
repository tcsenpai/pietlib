"""Automatic Mondrian-style decorative post-processor for finalized Piet grids.

Uses conservative static white-corridor reachability + 1-codel orthogonal isolation guards
to guarantee 100% semantic equivalence across *all* possible inputs and branches.
"""

from __future__ import annotations

from collections import deque
import random
from typing import Sequence

from .core import BLACK, COMMANDS, PALETTE, RGB, WHITE

# Reverse map RGB -> (hue, lightness) for static command decoding
_RGB_TO_HL: dict[RGB, tuple[int, int]] = {
    PALETTE[h][l]: (h, l) for h in range(6) for l in range(3)
}
_POINTER_DELTA = COMMANDS["pointer"]  # (3, 1)

# Curated Mondrian-compatible subsets of the canonical 20-color Piet palette
ART_PALETTES: dict[str, tuple[RGB, ...]] = {
    "mondrian": (
        PALETTE[0][1],  # red
        PALETTE[1][1],  # yellow
        PALETTE[4][1],  # blue
    ),
    "pastel": (
        PALETTE[0][0],  # light red
        PALETTE[1][0],  # light yellow
        PALETTE[3][0],  # light cyan
        PALETTE[4][0],  # light blue
    ),
    "ocean": (
        PALETTE[3][1],  # cyan
        PALETTE[4][1],  # blue
        PALETTE[4][2],  # dark blue
        PALETTE[3][0],  # light cyan
    ),
    "primary_dark": (
        PALETTE[0][2],  # dark red
        PALETTE[1][2],  # dark yellow
        PALETTE[4][2],  # dark blue
    ),
}

_DIRS = ((1, 0), (0, 1), (-1, 0), (0, -1))  # right, down, left, up


def _extract_chromatic_blocks(
    grid: Sequence[Sequence[RGB]],
) -> tuple[list[list[int]], list[RGB], list[list[list[tuple[int, int]]]]]:
    """Flood-fill 4-connected chromatic blocks and precompute their 8 (dp, cc) exit codels."""
    h = len(grid)
    w = len(grid[0]) if h else 0
    block_id = [[-1] * w for _ in range(h)]
    block_color: list[RGB] = []
    # exits[bid][dp][cc] = (ex, ey)
    exits: list[list[list[tuple[int, int]]]] = []

    cc_vecs = (
        ((0, -1), (0, 1)),   # right: left=up, right=down
        ((1, 0), (-1, 0)),   # down:  left=right, right=left
        ((0, 1), (0, -1)),   # left:  left=down, right=up
        ((-1, 0), (1, 0)),   # up:    left=left, right=right
    )

    for y in range(h):
        for x in range(w):
            px = grid[y][x]
            if px == WHITE or px == BLACK or block_id[y][x] != -1:
                continue
            bid = len(block_color)
            block_color.append(px)
            cells: list[tuple[int, int]] = []
            q = deque([(x, y)])
            block_id[y][x] = bid
            while q:
                cx, cy = q.popleft()
                cells.append((cx, cy))
                for dx, dy in _DIRS:
                    nx, ny = cx + dx, cy + dy
                    if 0 <= nx < w and 0 <= ny < h and block_id[ny][nx] == -1 and grid[ny][nx] == px:
                        block_id[ny][nx] = bid
                        q.append((nx, ny))

            b_exits: list[list[tuple[int, int]]] = []
            for dp, (dx, dy) in enumerate(_DIRS):
                dp_exits: list[tuple[int, int]] = []
                for cc in (0, 1):
                    ccx, ccy = cc_vecs[dp][cc]
                    best = max(cells, key=lambda p: (p[0] * dx + p[1] * dy, p[0] * ccx + p[1] * ccy))
                    dp_exits.append(best)
                b_exits.append(dp_exits)
            exits.append(b_exits)

    return block_id, block_color, exits


def compute_safe_mask(grid: Sequence[Sequence[RGB]]) -> list[list[bool]]:
    """Compute a boolean mask (`safe[y][x] == True`) of provably unreachable dead cells.

    Performs a sound static abstract-interpretation BFS from `(0, 0, DP=right)` over all
    reachable `(block_id, dp)` and `(white_x, white_y, dp)` states (exploring both CC=left
    and CC=right at every block and all 4 directions after any `pointer` command).
    Every non-white pixel, every statically reachable white corridor pixel, and every
    orthogonally adjacent guard cell (Manhattan distance 1) is marked forbidden.
    """
    h = len(grid)
    w = len(grid[0]) if h else 0
    if w == 0 or h == 0:
        return []

    block_id, block_color, exits = _extract_chromatic_blocks(grid)
    forbidden = [[grid[y][x] != WHITE for x in range(w)] for y in range(h)]
    forbidden[0][0] = True

    seen_blocks: set[tuple[int, int]] = set()
    seen_white: set[tuple[int, int, int]] = set()
    block_q: deque[tuple[int, int]] = deque()
    white_q: deque[tuple[int, int, int]] = deque()

    def push_block(bid: int, dp: int) -> None:
        st = (bid, dp)
        if st not in seen_blocks:
            seen_blocks.add(st)
            block_q.append(st)

    def push_white(wx: int, wy: int, dp: int) -> None:
        st = (wx, wy, dp)
        if st not in seen_white:
            seen_white.add(st)
            white_q.append(st)

    if block_id[0][0] != -1:
        push_block(block_id[0][0], 0)
    elif grid[0][0] == WHITE:
        push_white(0, 0, 0)

    while block_q or white_q:
        while block_q:
            bid, start_dp = block_q.popleft()
            src_hl = _RGB_TO_HL.get(block_color[bid])
            # Explore both possible incoming CC parities (0 and 1)
            for start_cc in (0, 1):
                dp, cc = start_dp, start_cc
                for attempt in range(8):
                    ex, ey = exits[bid][dp][cc]
                    dx, dy = _DIRS[dp]
                    nx, ny = ex + dx, ey + dy
                    if not (0 <= nx < w and 0 <= ny < h) or grid[ny][nx] == BLACK:
                        if attempt % 2 == 0:
                            cc ^= 1
                        else:
                            dp = (dp + 1) % 4
                        continue
                    if grid[ny][nx] == WHITE:
                        push_white(nx, ny, dp)
                    else:
                        nbid = block_id[ny][nx]
                        dst_hl = _RGB_TO_HL.get(block_color[nbid])
                        if src_hl is not None and dst_hl is not None:
                            dh = (dst_hl[0] - src_hl[0]) % 6
                            dl = (dst_hl[1] - src_hl[1]) % 3
                            if (dh, dl) == _POINTER_DELTA:
                                # Pointer can rotate DP to any of the 4 directions
                                for ndp in range(4):
                                    push_block(nbid, ndp)
                            else:
                                push_block(nbid, dp)
                        else:
                            push_block(nbid, dp)
                    break

        while white_q:
            wx, wy, dp = white_q.popleft()
            forbidden[wy][wx] = True
            dx, dy = _DIRS[dp]
            nx, ny = wx + dx, wy + dy
            if not (0 <= nx < w and 0 <= ny < h) or grid[ny][nx] == BLACK:
                push_white(wx, wy, (dp + 1) % 4)
            elif grid[ny][nx] == WHITE:
                push_white(nx, ny, dp)
            else:
                nbid = block_id[ny][nx]
                if nbid != -1:
                    push_block(nbid, dp)

    # Dilate forbidden mask by 1 orthogonal step (Manhattan distance 1)
    safe = [[True for _ in range(w)] for _ in range(h)]
    for y in range(h):
        for x in range(w):
            if forbidden[y][x]:
                safe[y][x] = False
                for dx, dy in _DIRS:
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < w and 0 <= ny < h:
                        safe[ny][nx] = False

    return safe


def _find_largest_rect(
    avail: list[list[bool]],
    min_w: int = 1,
    min_h: int = 1,
) -> tuple[int, int, int, int] | None:
    """Find the largest axis-aligned rectangle of True cells with `rw >= min_w, rh >= min_h`."""
    h = len(avail)
    w = len(avail[0]) if h else 0
    heights = [0] * w
    best_area = 0
    best: tuple[int, int, int, int] | None = None

    for y in range(h):
        row = avail[y]
        for x in range(w):
            heights[x] = heights[x] + 1 if row[x] else 0

        # Largest rectangle in histogram
        stack: list[tuple[int, int]] = []  # (start_x, height)
        for x in range(w + 1):
            cur_h = heights[x] if x < w else 0
            start = x
            while stack and stack[-1][1] > cur_h:
                sx, sh = stack.pop()
                rw = x - sx
                if rw >= min_w and sh >= min_h:
                    area = rw * sh
                    if area > best_area:
                        best_area = area
                        best = (sx, y - sh + 1, rw, sh)
                start = sx
            if cur_h > 0:
                stack.append((start, cur_h))

    return best


def _paint_bsp_mondrian(
    out: list[list[RGB]],
    x0: int,
    y0: int,
    rw: int,
    rh: int,
    colors: Sequence[RGB],
    color_prob: float,
    rng: random.Random,
    min_cell: int,
) -> None:
    """Recursively split rectangle (x0, y0, rw, rh) with black lines and fill Mondrian panels."""
    can_split_x = rw >= 2 * min_cell + 1
    can_split_y = rh >= 2 * min_cell + 1

    if (can_split_x or can_split_y) and (rw > 3 * min_cell or rh > 3 * min_cell or rng.random() < 0.72):
        # Prefer splitting along the longer axis for balanced Mondrian rectangles
        if can_split_x and can_split_y:
            split_x = (rw > rh * 1.25) or (not (rh > rw * 1.25) and rng.random() < 0.5)
        else:
            split_x = can_split_x

        if split_x:
            cut = rng.randint(x0 + min_cell, x0 + rw - min_cell - 1)
            for y in range(y0, y0 + rh):
                out[y][cut] = BLACK
            _paint_bsp_mondrian(out, x0, y0, cut - x0, rh, colors, color_prob, rng, min_cell)
            _paint_bsp_mondrian(out, cut + 1, y0, x0 + rw - (cut + 1), rh, colors, color_prob, rng, min_cell)
        else:
            cut = rng.randint(y0 + min_cell, y0 + rh - min_cell - 1)
            for x in range(x0, x0 + rw):
                out[cut][x] = BLACK
            _paint_bsp_mondrian(out, x0, y0, rw, cut - y0, colors, color_prob, rng, min_cell)
            _paint_bsp_mondrian(out, x0, cut + 1, rw, y0 + rh - (cut + 1), colors, color_prob, rng, min_cell)
        return

    # Leaf panel: leave mostly white with bold Mondrian primary color accents
    fill = rng.choice(colors) if rng.random() < color_prob else WHITE
    if fill != WHITE:
        for y in range(y0, y0 + rh):
            row = out[y]
            for x in range(x0, x0 + rw):
                row[x] = fill


def decorate_mondrian(
    grid: Sequence[Sequence[RGB]],
    *,
    palette: str | Sequence[RGB] = "mondrian",
    seed: int = 42,
    color_prob: float = 0.42,
    min_rect_area: int = 36,
    min_cell: int = 4,
    frame_regions: bool = True,
    max_regions: int = 120,
) -> list[list[RGB]]:
    """Return a Mondrian-decorated copy of `grid` with provably identical Piet execution.

    Only fills statically unreachable dead zones separated by at least 1 codel from all
    active chromatic blocks, reachable white slide corridors, and bounce mirrors.
    """
    colors = ART_PALETTES[palette] if isinstance(palette, str) else tuple(palette)
    if not colors:
        raise ValueError("palette must contain at least one canonical Piet RGB color")

    out = [list(row) for row in grid]
    avail = compute_safe_mask(grid)
    h = len(avail)
    w = len(avail[0]) if h else 0
    rng = random.Random(seed)

    # For large canvases (>500k codels), downsample `avail` into conservative `step x step`
    # blocks (True iff every pixel in the block is safe). Keeps rectangle finding O(1) fast
    # while remaining 100% sound (every painted pixel is strictly inside `avail`).
    step = 1
    if w * h > 500_000:
        step = max(4, int(((w * h) / 150_000) ** 0.5))

    if step > 1:
        ch = h // step
        cw = w // step
        c_avail = [[False] * cw for _ in range(ch)]
        for cy in range(ch):
            y_base = cy * step
            rows_slice = avail[y_base : y_base + step]
            c_row = c_avail[cy]
            for cx in range(cw):
                x_base = cx * step
                x_end = x_base + step
                if all(all(r[x_base:x_end]) for r in rows_slice):
                    c_row[cx] = True

        min_c = max(1, (min_cell + step - 1) // step)
        for _ in range(max_regions):
            rect = _find_largest_rect(c_avail, min_w=min_c, min_h=min_c)
            if rect is None:
                break
            cx0, cy0, crw, crh = rect
            x0, y0, rw, rh = cx0 * step, cy0 * step, crw * step, crh * step
            if rw * rh < min_rect_area:
                break
            for cy in range(cy0, cy0 + crh):
                c_avail[cy][cx0 : cx0 + crw] = [False] * crw
            if frame_regions and rw >= min_cell + 2 and rh >= min_cell + 2:
                out[y0][x0 : x0 + rw] = [BLACK] * rw
                out[y0 + rh - 1][x0 : x0 + rw] = [BLACK] * rw
                for y in range(y0, y0 + rh):
                    out[y][x0] = BLACK
                    out[y][x0 + rw - 1] = BLACK
                _paint_bsp_mondrian(
                    out, x0 + 1, y0 + 1, rw - 2, rh - 2, colors, color_prob, rng, max(min_cell, step)
                )
            else:
                _paint_bsp_mondrian(out, x0, y0, rw, rh, colors, color_prob, rng, max(min_cell, step))
        return out

    for _ in range(max_regions):
        rect = _find_largest_rect(avail, min_w=min_cell, min_h=min_cell)
        if rect is None:
            break
        x0, y0, rw, rh = rect
        if rw * rh < min_rect_area:
            break

        # Mark rectangle claimed
        for y in range(y0, y0 + rh):
            avail[y][x0 : x0 + rw] = [False] * rw

        if frame_regions and rw >= min_cell + 2 and rh >= min_cell + 2:
            out[y0][x0 : x0 + rw] = [BLACK] * rw
            out[y0 + rh - 1][x0 : x0 + rw] = [BLACK] * rw
            for y in range(y0, y0 + rh):
                out[y][x0] = BLACK
                out[y][x0 + rw - 1] = BLACK
            _paint_bsp_mondrian(
                out, x0 + 1, y0 + 1, rw - 2, rh - 2, colors, color_prob, rng, min_cell
            )
        else:
            _paint_bsp_mondrian(out, x0, y0, rw, rh, colors, color_prob, rng, min_cell)

    return out
