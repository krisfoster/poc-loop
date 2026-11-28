from pkg.convert import as_text, passthrough


def test_as_text() -> None:
    assert as_text(3) == "3"


def test_passthrough() -> None:
    assert passthrough(1) == 1
