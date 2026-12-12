"""
Unit tests for the exponentiation calculation type.

Covers the pure power() operation, the Exponentiation model's get_result() and
the factory, and the schema rules. Nothing is saved to the database.
"""
import math
from uuid import uuid4

import pytest
from pydantic import ValidationError

import app.models.user  # noqa: F401  (registers User so the Calculation mapper can configure)
from app.models.calculation import Calculation, Exponentiation
from app.operations import power
from app.schemas.calculation import CalculationBase, CalculationType, CalculationUpdate


# ---------------------------------------------------------------------------
# power()
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "base, exponent, expected",
    [
        (2, 10, 1024),
        (5, 0, 1),
        (0, 0, 1),            # Python's (and JavaScript's) convention
        (0, 5, 0),
        (2, -1, 0.5),
        (9, 0.5, 3),          # square root
        (-2, 3, -8),          # negative base, whole exponent
        (-2, 2, 4),
        (-8, 3.0, -512),      # 3.0 counts as a whole number
        (1.5, 2, 2.25),
    ],
    ids=["2^10", "x^0", "0^0", "0^5", "negative-exponent", "fractional-exponent",
         "negative-base-odd", "negative-base-even", "whole-float-exponent", "float-base"],
)
def test_power(base, exponent, expected):
    result = power(base, exponent)
    assert isinstance(result, float)
    assert math.isclose(result, expected)


@pytest.mark.parametrize(
    "base, exponent, message",
    [
        (0, -1, "zero to a negative power"),
        (0, -0.5, "zero to a negative power"),
        (-8, 0.5, "negative number to a fractional power"),
        (-1, 1 / 3, "negative number to a fractional power"),
        (10, 400, "too large"),
        (-10, 401, "too large"),
    ],
)
def test_power_rejects_undefined_or_huge_results(base, exponent, message):
    with pytest.raises(ValueError, match=message):
        power(base, exponent)


# ---------------------------------------------------------------------------
# Exponentiation model
# ---------------------------------------------------------------------------
def test_factory_creates_exponentiation():
    calc = Calculation.create("exponentiation", uuid4(), [3, 4])
    assert isinstance(calc, Exponentiation)
    assert calc.get_result() == 81


def test_factory_is_case_insensitive():
    assert isinstance(Calculation.create("Exponentiation", uuid4(), [2, 2]), Exponentiation)


@pytest.mark.parametrize("inputs", [[2], [2, 3, 2], []])
def test_exponentiation_requires_exactly_two_inputs(inputs):
    calc = Exponentiation(user_id=uuid4(), inputs=inputs)
    with pytest.raises(ValueError, match="exactly two numbers"):
        calc.get_result()


def test_exponentiation_requires_a_list():
    calc = Exponentiation(user_id=uuid4(), inputs="2, 3")
    with pytest.raises(ValueError, match="must be a list"):
        calc.get_result()


def test_exponentiation_propagates_power_errors():
    calc = Exponentiation(user_id=uuid4(), inputs=[0, -2])
    with pytest.raises(ValueError, match="zero to a negative power"):
        calc.get_result()


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------
def test_exponentiation_is_a_calculation_type():
    assert CalculationType("exponentiation") is CalculationType.EXPONENTIATION


def test_schema_accepts_valid_exponentiation():
    data = CalculationBase(type="EXPONENTIATION", inputs=[2, 8])
    assert data.type == CalculationType.EXPONENTIATION
    assert data.inputs == [2, 8]


@pytest.mark.parametrize(
    "inputs, message",
    [
        ([2, 3, 4], "exactly two numbers"),
        ([0, -1], "zero to a negative power"),
        ([-4, 0.5], "fractional power"),
        ([10, 1000], "too large"),
    ],
)
def test_schema_rejects_invalid_exponentiation(inputs, message):
    with pytest.raises(ValidationError, match=message):
        CalculationBase(type="exponentiation", inputs=inputs)


def test_other_types_still_accept_more_than_two_inputs():
    assert CalculationBase(type="addition", inputs=[1, 2, 3]).inputs == [1, 2, 3]


def test_update_schema_accepts_exponentiation_type():
    """The type can be switched by PATCH; the input rules are checked on recompute."""
    assert CalculationUpdate(type="exponentiation").type == CalculationType.EXPONENTIATION
