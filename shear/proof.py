"""Whether the steps of a proof show that no integers satisfy some relations.

``linear.py`` searches, and a mistake in it must not let a false claim pass. So it writes its steps down and
this module repeats them. It searches nothing: it only adds, multiplies and compares. ``proof.sr`` is the same
in SHEAR and says what a proof looks like.

The caller passes integers in tuples, and rows with at least a constant. ``proof.sr`` has types that say so, and
here nothing checks it.
"""

from __future__ import annotations

from typing import Any

Row = tuple[int, ...]  # a constant and the factor of each name


def confirmed(rows: tuple[Row, ...], apart: tuple[Row, ...], proof: Any) -> bool:
    """Whether no integers make each of ``rows`` at most 0 and none of ``apart`` 0, by this proof."""

    if not rows and not apart:
        return False

    width = len((*rows, *apart)[0])

    if any(len(row) != width for row in (*rows, *apart)):
        return False

    todo = [(rows, proof)]

    while todo:
        known, (cuts, end) = todo.pop()

        for parts, by, new in cuts:
            total = _sum(known, parts, width)

            # Each factor is divided without a rest. The constant is rounded up, not further.
            if total is None or by < 1 or len(new) != width or by * (new[0] - 1) >= total[0] or any(
                    by * factor != whole for factor, whole in zip(new[1:], total[1:])):
                return False

            known = (*known, new)

        if end[0] == "sum":
            total = _sum(known, end[1], width)

            if total is None or total[0] <= 0 or any(total[1:]):
                return False

            continue

        if end[0] == "split":
            form = end[1]
            low = form
        else:
            if not 0 <= end[1] < len(apart):
                return False

            form = apart[end[1]]
            low = (form[0] + 1, *form[1:])

        if len(form) != width:
            return False

        high = (1 - form[0], *(-factor for factor in form[1:]))
        todo += [((*known, low), end[2]), ((*known, high), end[3])]

    return True


def _sum(known: tuple[Row, ...], parts: tuple[tuple[int, int], ...], width: int) -> Row | None:
    """The rows of ``parts``, each as often as it says. None if one is not known or taken away."""

    if any(not 0 <= row < len(known) or times < 0 for row, times in parts):
        return None

    return tuple(sum(known[row][at] * times for row, times in parts) for at in range(width))
