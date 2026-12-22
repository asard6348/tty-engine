_NAME = "ttyengine"


def _pyproject_version():
    import re
    from pathlib import Path

    table = re.compile(r"^\s*\[+\s*([^\[\]]+?)\s*\]+\s*(?:#.*)?$")
    field = re.compile(r"""^\s*(name|version)\s*=\s*(?:"([^"]*)"|'([^']*)')\s*(?:#.*)?$""")
    try:
        with open(Path(__file__).resolve().parent.parent / "pyproject.toml", encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return None
    fields = {}
    current = None
    for line in lines:
        header = table.match(line)
        if header:
            current = header.group(1)
            continue
        found = field.match(line) if current == "project" else None
        if found:
            fields[found.group(1)] = found.group(2) if found.group(2) is not None else found.group(3)
    return fields.get("version") if fields.get("name") == _NAME else None


def _installed_version():
    try:
        from importlib.metadata import version
        return version(_NAME)
    except Exception:
        return None


__all__ = ["Session", "World", "Simulation", "Task", "start", "net", "pure", "stateless", "native", "purity", "__version__"]


import importlib

def __getattr__(name):
    if name == "__version__":
        value = _installed_version() or _pyproject_version() or "0+unknown"
        globals()["__version__"] = value
        return value
    if name in ("Session", "World", "Simulation", "Task", "start"):
        submod = importlib.import_module(".launcher", __name__)
        return getattr(submod, name)
    if name == "net":
        return importlib.import_module(".net", __name__)
    if name == "pure":
        return importlib.import_module(".components.shared", __name__).pure
    if name == "purity":
        return importlib.import_module(".purity", __name__)
    if name == "native":
        return importlib.import_module(".nativefn", __name__).native
    if name == "stateless":
        return importlib.import_module(".components.shared", __name__).stateless
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
