import ast
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ttyengine")
OUT = os.path.join(ROOT, "_internal_names.py")


def collect():
    names = set()
    for base, _, files in os.walk(ROOT):
        for name in files:
            if not name.endswith(".py") or name == "_internal_names.py":
                continue
            with open(os.path.join(base, name), encoding="utf-8") as f:
                tree = ast.parse(f.read())
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in ("self", "cls"):
                    attr = node.attr
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    attr = node.name
                else:
                    continue
                if attr.startswith("_") and not attr.startswith("__"):
                    names.add(attr)
    return names


def render(names):
    lines = ["NAMES = frozenset(("]
    lines += ["    %r," % n for n in sorted(names)]
    lines.append("))")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    text = render(collect())
    if "--check" in sys.argv:
        with open(OUT, encoding="utf-8") as f:
            sys.exit(0 if f.read() == text else 1)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
