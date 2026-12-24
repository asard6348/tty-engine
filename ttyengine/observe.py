def arity(callback):
    found = _ARITY.get(callback) if callback.__hash__ else None
    if found is None:
        import inspect
        found = len(inspect.signature(callback).parameters)
        if callback.__hash__:
            if len(_ARITY) >= 256:
                _ARITY.clear()
            _ARITY[callback] = found
    return found


_ARITY = {}


def invoke(callback, params, *args):
    if params >= len(args):
        return callback(*args)
    return callback(*args[:params])


def once_only(callback, match, remove):
    params = arity(callback)
    fired = [False]

    def wrapped(*args):
        if fired[0] or (match is not None and (not args or args[0] != match)):
            return
        fired[0] = True
        remove(wrapped)
        invoke(callback, params, *args)

    wrapped.__wrapped__ = callback
    return wrapped
