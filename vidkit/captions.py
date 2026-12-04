"""Caption line breaking and timing, shared by burned-in captions and the VTT sidecar."""
from __future__ import annotations
import re

_SMALL = {"a", "an", "the", "of", "to", "in", "on", "for", "with", "and", "or", "at", "by",
          "from", "as", "is", "are", "was", "be", "it", "its", "our", "we", "i", "you", "that"}
_NUM = re.compile(r"^[#(]?\d")


def _break_cost(prev, nxt):
    """Cost of ending a line after `prev` when `nxt` starts the next one."""
    c = 0.0
    if prev[-1] in ".?!;":
        c -= 40
    elif prev[-1] in ",:":
        c -= 20
    if _NUM.match(nxt) or (_NUM.match(prev) and prev[-1] not in ".,;:?!"):
        c += 60                      # keep a number with its label and its noun ("PR 1234", "2,760 tests")
    if prev.lower().strip("\"'(") in _SMALL:
        c += 30                      # don't strand an article or preposition at a line end
    return c


def split_lines(text, maxc=42):
    """Break text into caption lines of at most maxc characters, preferring breaks at
    punctuation and never splitting a number from its neighbours when a fit exists.
    A single word longer than maxc gets a line of its own."""
    words = text.split()
    n = len(words)
    if not n:
        return []
    INF = float("inf")
    best = [0.0] + [INF] * n         # best[j]: cost of words[:j] as whole lines
    prev = [0] * (n + 1)
    for j in range(1, n + 1):
        length = -1
        for i in range(j - 1, -1, -1):
            length += len(words[i]) + 1
            if length > maxc and i < j - 1:
                break
            if best[i] == INF:
                continue
            last = j == n
            slack = 0.0 if last else ((maxc - length) / maxc) ** 2 * 100
            cost = best[i] + 10 + slack
            if not last:
                cost += _break_cost(words[j - 1], words[j])
            elif i > 0 and length < maxc * 0.25:
                cost += 50               # orphan: a short last line
            if cost < best[j]:
                best[j], prev[j] = cost, i
    lines, j = [], n
    while j > 0:
        i = prev[j]
        lines.append(" ".join(words[i:j]))
        j = i
    return lines[::-1]


def timed(lines, t0, t1):
    """Spread lines over [t0, t1] in proportion to their length: [(text, start, end)]."""
    span = max(0.1, t1 - t0)
    total = sum(len(l) for l in lines) or 1
    out, t = [], t0
    for l in lines:
        d = span * len(l) / total
        out.append((l, round(t, 2), round(t + d, 2)))
        t += d
    return out
