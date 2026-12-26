import heapq
import itertools
import math

from . import rules as _rules
from .spatial import cellat


def blocked(objs, ignore, where=None):
    accept = _rules._accept(where, ignore)
    found = set()
    for obj in objs:
        t = getattr(obj, 'transform', None)
        if t is None or not t.show or not t.projected or t.billboard or not accept(obj):
            continue
        key = (t._rev, tuple(t._p), len(t._p), tuple(t._turns.items()), t._rotation, id(t._sprite), t.rtext)
        held = t.__dict__.get('_path_cache')
        if held is None or held[0] != key:
            held = t.__dict__['_path_cache'] = (key, frozenset(t.volume.cells()), t._sprite)
        found.update(held[1])
    return found


def path(solid, start, goal, aspect=0.5, ground=False, diagonal=True, size=(), margin=4, limit=50000, partial=False,
         flat=False, center=False, axes=3):
    n = axes
    size = tuple(size) + (1,) * (n - len(size))
    shift = [v // 2 if center else 0 for v in size]
    start, goal = [tuple([v - s for v, s in zip(cellat((tuple(p) + (0,) * n)[:n]), shift)]) for p in (start, goal)]
    if flat:
        goal = (goal[0], start[1]) + goal[2:]
    every = list(solid) + [start, goal]
    low = [min([c[i] for c in every]) - margin for i in range(n)]
    high = [max([c[i] for c in every]) + margin for i in range(n)]
    body = list(itertools.product(*[range(v) for v in size]))
    base = [cell for cell in body if not cell[1]]
    scale = (aspect,) + (1.0,) * (n - 1)

    def add(a, b):
        return tuple([x + y for x, y in zip(a, b)])

    def hits(c):
        return any([add(c, cell) in solid for cell in body])

    def free(c):
        if not all([low[i] <= c[i] <= high[i] for i in range(n)]) or hits(c):
            return False
        return not ground or any([(c[0] + cell[0], c[1] - 1) + add(c[2:], cell[2:]) in solid for cell in base])

    moves = [m for m in itertools.product((-1, 0, 1), repeat=n) if any(m)]
    if ground:
        moves = [m for m in moves if any(m[:1] + m[2:]) and (diagonal or sum(map(abs, m[:1] + m[2:])) == 1)]
    elif not diagonal:
        moves = [m for m in moves if sum(map(abs, m)) == 1]
    if flat:
        moves = [m for m in moves if not m[1]]
    moves = [(m, math.sqrt(sum([(v * s) ** 2 for v, s in zip(m, scale)]))) for m in moves]

    def guess(c):
        return math.sqrt(sum([((a - b) * s) ** 2 for a, b, s in zip(c, goal, scale)]))

    if not partial and not free(goal):
        return None
    cost = {start: 0.0}
    came = {}
    queue = [(guess(start), 0.0, start)]
    visited = 0
    best = (guess(start), start)

    def trace(here):
        found = [here]
        while found[-1] in came:
            found.append(came[found[-1]])
        return [add(c, shift) for c in found[::-1]]

    while queue and visited < limit:
        _, spent, here = heapq.heappop(queue)
        if spent > cost[here]:
            continue
        if here == goal:
            return trace(here)
        if partial:
            best = min(best, (guess(here), here))
        visited += 1
        for move, length in moves:
            step = add(here, move)
            total = spent + length
            if total >= cost.get(step, math.inf) or not free(step):
                continue
            if diagonal and not ground and sum(map(abs, move)) > 1:
                if any([hits(here[:i] + (here[i] + move[i],) + here[i + 1:]) for i in range(n) if move[i]]):
                    continue
            cost[step] = total
            came[step] = here
            heapq.heappush(queue, (total + guess(step), total, step))
    return trace(best[1]) if partial else None
