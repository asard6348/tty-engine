_CONDITIONS = {
    'physical': lambda o, p: p is not None,
    'solid': lambda o, p: p is not None and bool(p.solid) and not p.phantom,
    'phantom': lambda o, p: p is not None and bool(p.phantom),
    'dynamic': lambda o, p: p is not None and bool(p.dynamic),
    'static': lambda o, p: p is not None and not p.dynamic,
}

def _condition(name):
    negate = name.startswith('!')
    check = _CONDITIONS.get(name[1:] if negate else name)
    if check is None:
        raise ValueError('unknown affect condition: ' + name)
    return lambda o: check(o, getattr(o, 'physics', None)) != negate

def _matches(rule, o):
    if rule is None:
        return True
    if isinstance(rule, str):
        return _condition(rule)(o)
    if hasattr(rule, 'transform'):
        return rule is o
    if callable(rule):
        return bool(rule(o))
    return any(_matches(r, o) for r in rule)

def _compile(rule):
    if rule is None:
        return None
    ids = set()
    checks = []
    def walk(r):
        if isinstance(r, str):
            checks.append(_condition(r))
        elif hasattr(r, 'transform'):
            ids.add(id(r))
        elif callable(r):
            checks.append(lambda o, r=r: bool(r(o)))
        else:
            for item in r:
                walk(item)
    walk(rule)
    return lambda o: id(o) in ids or any(c(o) for c in checks)

def _accept(where=None, ignore=()):
    rule = _compile(where)
    if ignore is None:
        ignore = ()
    elif hasattr(ignore, 'transform'):
        ignore = (ignore,)
    skip = {id(getattr(o, 'obj', o)) for o in ignore}
    return lambda o: id(o) not in skip and (rule is None or rule(o))
