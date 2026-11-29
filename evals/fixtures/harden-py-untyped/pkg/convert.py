from typing import Any


def as_text(value):
    return str(value)


def passthrough(x: Any) -> Any:
    return x
