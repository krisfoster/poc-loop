from pkg.feature import classify


def test_negative() -> None:
    assert classify(-1) == "negative"


def test_zero() -> None:
    assert classify(0) == "zero"


def test_small() -> None:
    assert classify(3) == "small"
