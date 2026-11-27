from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re

_SUFFIXES = {
    "k": Decimal(1_000),
    "m": Decimal(1_000_000),
    "gb": Decimal(100_000_000),
}

def parse_coin(value: str) -> int:
    """Parse 6,3m / 6.3m / 1,45gb / 250k / 6300000 to integer Noah.

    Decimal separator is the last comma/dot when a suffix is present.
    Without suffix, only integer input is accepted to avoid ambiguous grouping.
    """
    if value is None:
        raise ValueError("Coin değeri boş olamaz.")
    raw = str(value).strip().lower().replace(" ", "")
    if not raw:
        raise ValueError("Coin değeri boş olamaz.")
    match = re.fullmatch(r"([+-]?[0-9]+(?:[.,][0-9]+)?)\s*(gb|m|k)?", raw)
    if not match:
        raise ValueError("Geçersiz tutar. Örnek: 6,3m / 1.45gb / 250k / 6300000")
    number, suffix = match.groups()
    if suffix is None and not re.fullmatch(r"[+-]?[0-9]+", number):
        raise ValueError("Birim olmadan ondalıklı değer kullanmayın.")
    normalized = number.replace(",", ".")
    try:
        amount = Decimal(normalized)
        multiplier = _SUFFIXES.get(suffix, Decimal(1))
        result = (amount * multiplier).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, KeyError):
        raise ValueError("Coin tutarı çözümlenemedi.")
    if result < 0:
        raise ValueError("Negatif Coin tutarı girilemez.")
    if result > 9_000_000_000_000_000:
        raise ValueError("Coin tutarı izin verilen sınırı aşıyor.")
    return int(result)

def format_coin(value: int, unit: str = "Coin") -> str:
    value = int(value)
    if unit == "M":
        return f"{value / 1_000_000:,.2f} M".replace(",", "X").replace(".", ",").replace("X", ".")
    if unit == "GB":
        return f"{value / 100_000_000:,.3f} GB".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{value:,} Coin".replace(",", ".")
