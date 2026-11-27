import pytest
from app.core.coin import parse_coin

@pytest.mark.parametrize(("value","expected"), [
    ("6,3m", 6_300_000),
    ("6.3m", 6_300_000),
    ("1,45gb", 145_000_000),
    ("1.45gb", 145_000_000),
    ("250k", 250_000),
    ("6300000", 6_300_000),
])
def test_parse_coin(value, expected):
    assert parse_coin(value) == expected

def test_reject_ambiguous_decimal_without_suffix():
    with pytest.raises(ValueError):
        parse_coin("6,3")
