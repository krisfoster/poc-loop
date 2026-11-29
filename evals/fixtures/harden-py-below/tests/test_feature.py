from pkg.feature import classify


def test_negative() -> None:
    assert classify(-1) == "negative"
