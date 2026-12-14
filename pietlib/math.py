"""Math, comparison, and number-theory primitives for Piet."""

from __future__ import annotations

from .core import Widget, empty_widget, seq
from .flow import if_nonzero, while_loop
from .stack import (
    add,
    div,
    dup,
    dup2,
    greater,
    mod,
    mul,
    nip,
    not_,
    over,
    pop,
    push_const,
    roll,
    sub,
    swap,
)


def eq() -> Widget:
    """[a, b] -> [1 if a == b else 0]."""
    return seq(sub(), not_())


def neq() -> Widget:
    """[a, b] -> [1 if a != b else 0]."""
    return seq(sub(), not_(), not_())


def gt() -> Widget:
    """[a, b] -> [1 if a > b else 0]."""
    return greater()


def lt() -> Widget:
    """[a, b] -> [1 if a < b else 0]."""
    return seq(swap(), greater())


def lte() -> Widget:
    """[a, b] -> [1 if a <= b else 0]."""
    return seq(greater(), not_())


def gte() -> Widget:
    """[a, b] -> [1 if a >= b else 0]."""
    return seq(swap(), greater(), not_())


def neg() -> Widget:
    """[x] -> [-x]."""
    return seq(push_const(0), swap(), sub())


def abs_() -> Widget:
    """[x] -> [|x|]."""
    return seq(dup(), push_const(0), swap(), greater(), if_nonzero(neg(), empty_widget()))


def sign() -> Widget:
    """Branchless sign: [x] -> [-1 if x < 0, 0 if x == 0, 1 if x > 0]."""
    return seq(
        dup(),
        push_const(0),
        greater(),           # [x, x > 0]
        swap(),
        push_const(0),
        swap(),
        greater(),           # [x > 0, 0 > x]
        sub(),               # (x > 0) - (x < 0)
    )


def min_() -> Widget:
    """[a, b] -> [min(a, b)]."""
    return seq(dup2(), greater(), if_nonzero(nip(), pop()))


def max_() -> Widget:
    """[a, b] -> [max(a, b)]."""
    return seq(dup2(), greater(), if_nonzero(pop(), nip()))


def clamp() -> Widget:
    """[x, lo, hi] -> [min(max(x, lo), hi)]."""
    return seq(roll(3, 1), max_(), min_())


def divmod_() -> Widget:
    """[a, b] -> [a // b, a % b] (non-negative operands)."""
    return seq(dup2(), div(), roll(3, 1), mod())


def gcd() -> Widget:
    """Euclidean GCD: [a, b] -> [gcd(|a|, |b|)]."""
    return seq(
        abs_(),
        swap(),
        abs_(),
        swap(),
        while_loop(dup(), seq(dup(), roll(3, 1), mod())),
        pop(),
    )


def isqrt() -> Widget:
    """Integer square root via Newton's method: [n] -> [floor(sqrt(n))] for n >= 0."""
    newton = seq(
        dup(),               # [n, x=n]
        dup(),
        push_const(2),
        div(),               # [n, x=n, x_next=n//2]
        while_loop(
            seq(dup2(), greater()),  # while x > x_next
            seq(
                nip(),       # [n, x']
                dup2(),      # [n, x', n, x']
                div(),       # [n, x', n // x']
                over(),      # [n, x', n // x', x']
                add(),
                push_const(2),
                div(),       # [n, x', new_next]
            ),
        ),
        pop(),               # drop new_next -> [n, x']
        nip(),               # drop n -> [x']
    )
    return seq(dup(), push_const(2), swap(), greater(), if_nonzero(empty_widget(), newton))


def pow_int() -> Widget:
    """Integer exponentiation by squaring: [base, exp] -> [base ** exp] for exp >= 0."""
    # Loop state: [base, exp, acc=1]
    cond = seq(over(), push_const(0), greater())
    mul_acc = seq(roll(3, 2), dup(), roll(4, 1), mul())  # [base, exp, acc*base]
    body = seq(
        over(),
        push_const(2),
        mod(),
        if_nonzero(mul_acc, empty_widget()),
        # base = base * base
        roll(3, 2),          # [exp, acc, base]
        dup(),
        mul(),               # [exp, acc, base^2]
        roll(3, 1),          # [base^2, exp, acc]
        # exp = exp // 2
        swap(),
        push_const(2),
        div(),
        swap(),              # [base^2, exp//2, acc]
    )
    return seq(push_const(1), while_loop(cond, body), roll(3, 1), pop(), pop())
