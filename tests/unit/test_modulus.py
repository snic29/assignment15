"""
Unit tests for the modulus calculation type.

Covers the pure modulo() operation, the Modulus model's get_result() and the
factory, and the schema rules. Nothing is saved to the database.
"""
import math
from uuid import uuid4

import pytest
from pydantic import ValidationError

import app.models.user  # noqa: F401  (registers User so the Calculation mapper can configure)
from app.models.calculation import Calculation, Modulus
from app.operations import modulo
from app.schemas.calculation import CalculationBase, CalculationType, CalculationUpdate


# ---------------------------------------------------------------------------
# modulo()
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "a, b, expected",
    [
        (10, 3, 1),
        (9, 3, 0),
        (3, 10, 3),         # dividend smaller than divisor
        (0, 5, 0),
        (7.5, 2, 1.5),      # floats
        (10, 2.5, 0),
        (-7, 3, 2),         # sign follows the divisor (Python's floored modulus)
        (7, -3, -2),
        (-7, -3, -1),
    ],
    ids=["10%3", "exact", "smaller-dividend", "zero-dividend", "float-dividend",
         "float-divisor", "negative-dividend", "negative-divisor", "both-negative"],
)
def test_modulo(a, b, expected):
    assert math.isclose(modulo(a, b), expected)


@pytest.mark.parametrize("b", [0, 0.0])
def test_modulo_by_zero_is_rejected(b):
    with pytest.raises(ValueError, match="modulus by zero"):
        modulo(10, b)


# ---------------------------------------------------------------------------
# Modulus model
# ---------------------------------------------------------------------------
def test_factory_creates_modulus():
    calc = Calculation.create("modulus", uuid4(), [17, 5])
    assert isinstance(calc, Modulus)
    assert calc.get_result() == 2


def test_factory_is_case_insensitive():
    assert isinstance(Calculation.create("MODULUS", uuid4(), [5, 2]), Modulus)


@pytest.mark.parametrize(
    "inputs, expected",
    [([100, 7, 3], 2), ([100, 30, 7], 3), ([-10, 4, 3], 2)],
    ids=["100%7%3", "100%30%7", "negative-start"],
)
def test_modulus_reads_left_to_right(inputs, expected):
    assert Modulus(user_id=uuid4(), inputs=inputs).get_result() == expected


@pytest.mark.parametrize("inputs", [[10, 0], [10, 3, 0]])
def test_modulus_rejects_zero_divisor(inputs):
    with pytest.raises(ValueError, match="modulus by zero"):
        Modulus(user_id=uuid4(), inputs=inputs).get_result()


def test_modulus_allows_zero_as_first_number():
    assert Modulus(user_id=uuid4(), inputs=[0, 4]).get_result() == 0


@pytest.mark.parametrize("inputs", [[5], []])
def test_modulus_requires_two_inputs(inputs):
    with pytest.raises(ValueError, match="at least two numbers"):
        Modulus(user_id=uuid4(), inputs=inputs).get_result()


def test_modulus_requires_a_list():
    with pytest.raises(ValueError, match="must be a list"):
        Modulus(user_id=uuid4(), inputs="10, 3").get_result()


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------
def test_modulus_is_a_calculation_type():
    assert CalculationType("modulus") is CalculationType.MODULUS


def test_schema_accepts_valid_modulus():
    data = CalculationBase(type="Modulus", inputs=[100, 7, 3])
    assert data.type == CalculationType.MODULUS


@pytest.mark.parametrize("inputs", [[10, 0], [10, 3, 0]])
def test_schema_rejects_zero_divisor(inputs):
    with pytest.raises(ValidationError, match="modulus by zero"):
        CalculationBase(type="modulus", inputs=inputs)


def test_schema_allows_zero_as_first_number():
    assert CalculationBase(type="modulus", inputs=[0, 3]).inputs == [0, 3]


def test_update_schema_accepts_modulus_type():
    assert CalculationUpdate(type="modulus").type == CalculationType.MODULUS
