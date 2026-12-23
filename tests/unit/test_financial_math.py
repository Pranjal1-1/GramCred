"""Unit tests for exact Decimal/minor-unit monetary arithmetic."""

from __future__ import annotations

from decimal import Decimal

import pytest

from gramcred.domain.entities.financial import (
    InvalidAmountError,
    decimal_to_minor,
    minor_to_decimal,
    parse_amount_minor,
)


class TestMonetaryMath:
    """Verifies exact integer minor-unit conversions without floating point error."""

    def test_decimal_round_trip(self) -> None:
        # Classic binary-float trap: 0.1 + 0.2 == 0.30000000000000004
        total_minor = parse_amount_minor("0.10") + parse_amount_minor("0.20")
        assert total_minor == 30
        assert minor_to_decimal(total_minor) == Decimal("0.30")
        assert decimal_to_minor(Decimal("1234.56")) == 123456
        assert parse_amount_minor("1,250.75") == 125075

    @pytest.mark.parametrize(
        "bad",
        ["", "abc", "NaN", "Infinity", "-10.00", "0", "12.345"],
    )
    def test_rejects_invalid_amounts(self, bad: str) -> None:
        with pytest.raises(InvalidAmountError):
            parse_amount_minor(bad)

    def test_allows_negative_only_when_requested(self) -> None:
        assert parse_amount_minor("-50.25", allow_negative=True) == -5025
        with pytest.raises(InvalidAmountError):
            parse_amount_minor(True)  # type: ignore[arg-type]
