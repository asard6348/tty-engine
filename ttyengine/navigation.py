import heapq
import itertools
import math


def blocked(objs, ignore):
    skip = {id(o) for o in ignore}
    found = set()
    for obj in objs:
        t = getattr(obj, 'transform', None)
        if t is None or id(obj) in skip or not t.show or not t.projected or t.billboard:
            continue
        key = (t._rev, tuple(t._p), tuple(t._turns.items()), t._rotation, id(t._sprite), t.rtext)
        held = t.__dict__.get('_path_cache')
        if held is None or held[0] != key:
            held = t.__dict__['_path_cache'] = (key, frozenset([cell[:3] for cell in t.volume.cells()]), t._sprite)
        found.update(held[1])
    return found


def path(solid, start, goal, aspect=0.5, ground=False, diagonal=True, size=(1, 1, 1), margin=4, limit=50000, partial=False, flat=False):
    start = tuple([int(v) for v in start[:3]])
    goal = tuple([int(v) for v in goal[:3]])
    if flat:
        goal = (goal[0], start[1], goal[2])
    every = list(solid) + [start, goal]
    low = [min([c[i] for c in every]) - margin for i in range(3)]
    high = [max([c[i] for c in every]) + margin for i in range(3)]
    body = list(itertools.product(*[range(n) for n in size]))
    scale = (aspect, 1.0, 1.0)

    def free(c):
        if not all([low[i] <= c[i] <= high[i] for i in range(3)]):
            return False
        if any([(c[0] + x, c[1] + y, c[2] + z) in solid for x, y, z in body]):
            return False
        return not ground or any([(c[0] + x, c[1] - 1, c[2] + z) in solid for x in range(size[0]) for z in range(size[2])])

    if ground:
        moves = [(x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1)
                 if (x or z) and (diagonal or not (x and z))]
    else:
        moves = [m for m in itertools.product((-1, 0, 1), repeat=3) if any(m) and (diagonal or sum(map(abs, m)) == 1)]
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
        return found[::-1]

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
            step = (here[0] + move[0], here[1] + move[1], here[2] + move[2])
            total = spent + length
            if total >= cost.get(step, math.inf) or not free(step):
                continue
            if diagonal and sum(map(abs, move)) > 1 and not ground:
                if any([(here[0] + (move[0] if i == 0 else 0), here[1] + (move[1] if i == 1 else 0),
                         here[2] + (move[2] if i == 2 else 0)) in solid for i in range(3) if move[i]]):
                    continue
            cost[step] = total
            came[step] = here
            heapq.heappush(queue, (total + guess(step), total, step))
    return trace(best[1]) if partial else None
