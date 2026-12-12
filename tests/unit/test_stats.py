"""
Unit tests for the usage report: summarize_calculations() and the
CalculationStats schema. Plain objects stand in for database rows.
"""
from datetime import datetime
from types import SimpleNamespace

import pytest

from app.schemas.calculation import CalculationStats, CalculationType
from app.stats import summarize_calculations

ALL_TYPES = [t.value for t in CalculationType]


def calc(type_, inputs, created_at=datetime(2026, 1, 1)):
    return SimpleNamespace(type=type_, inputs=inputs, created_at=created_at)


def test_empty_history():
    stats = summarize_calculations([])
    assert stats == {
        "total_calculations": 0,
        "total_operands": 0,
        "average_operands": None,
        "most_used_type": None,
        "by_type": {t: 0 for t in ALL_TYPES},
        "first_calculation_at": None,
        "last_calculation_at": None,
    }


def test_single_calculation():
    stats = summarize_calculations([calc("division", [100, 4])])
    assert stats["total_calculations"] == 1
    assert stats["total_operands"] == 2
    assert stats["average_operands"] == 2
    assert stats["most_used_type"] == "division"
    assert stats["by_type"]["division"] == 1


def test_mixed_history():
    stats = summarize_calculations([
        calc("addition", [1, 2, 3]),
        calc("addition", [10, 5]),
        calc("multiplication", [2, 3, 4, 5]),
        calc("exponentiation", [2, 10]),
    ])
    assert stats["total_calculations"] == 4
    assert stats["total_operands"] == 11
    assert stats["average_operands"] == pytest.approx(11 / 4)
    assert stats["most_used_type"] == "addition"
    assert stats["by_type"] == {
        "addition": 2, "subtraction": 0, "multiplication": 1,
        "division": 0, "exponentiation": 1, "modulus": 0,
    }


def test_by_type_lists_every_type_in_enum_order():
    stats = summarize_calculations([calc("modulus", [7, 3])])
    assert list(stats["by_type"]) == ALL_TYPES


JAN, FEB, MAR = datetime(2026, 1, 1), datetime(2026, 2, 1), datetime(2026, 3, 1)


def test_higher_count_wins_over_recent_use():
    stats = summarize_calculations([
        calc("addition", [1, 1], JAN),
        calc("addition", [1, 1], JAN),
        calc("modulus", [7, 3], MAR),
    ])
    assert stats["most_used_type"] == "addition"


@pytest.mark.parametrize(
    "subtraction_at, modulus_at, expected",
    [(JAN, FEB, "modulus"), (FEB, JAN, "subtraction")],
    ids=["later-type-listed-last", "later-type-listed-first"],
)
def test_tie_goes_to_most_recently_used_type(subtraction_at, modulus_at, expected):
    stats = summarize_calculations([
        calc("subtraction", [5, 1], subtraction_at),
        calc("modulus", [7, 3], modulus_at),
    ])
    assert stats["most_used_type"] == expected


def test_tie_uses_each_types_newest_calculation():
    """Division's newest (March) is later than addition's newest (February)."""
    stats = summarize_calculations([
        calc("addition", [1, 1], FEB),
        calc("addition", [1, 1], JAN),
        calc("division", [8, 2], MAR),
        calc("division", [8, 2], JAN),
    ])
    assert stats["most_used_type"] == "division"


def test_tie_at_the_same_moment_goes_to_type_listed_first():
    stats = summarize_calculations([
        calc("modulus", [7, 3], FEB),
        calc("subtraction", [5, 1], FEB),
    ])
    assert stats["most_used_type"] == "subtraction"


def test_tie_without_dates_goes_to_type_listed_first():
    stats = summarize_calculations([
        calc("modulus", [7, 3], None),
        calc("subtraction", [5, 1], None),
    ])
    assert stats["most_used_type"] == "subtraction"


def test_tie_prefers_a_dated_type_over_an_undated_one():
    stats = summarize_calculations([
        calc("subtraction", [5, 1], None),
        calc("modulus", [7, 3], JAN),
    ])
    assert stats["most_used_type"] == "modulus"


def test_missing_inputs_count_as_zero_operands():
    stats = summarize_calculations([calc("addition", None), calc("addition", [1, 2, 3])])
    assert stats["total_operands"] == 3
    assert stats["average_operands"] == 1.5


def test_no_average_result_is_reported():
    """An average across different operations means nothing, so it is not part of the report."""
    assert "average_result" not in summarize_calculations([calc("addition", [1, 2])])


def test_first_and_last_dates_ignore_input_order():
    jan, mar, feb = datetime(2026, 1, 5), datetime(2026, 3, 1), datetime(2026, 2, 10)
    stats = summarize_calculations([
        calc("addition", [1, 2], mar),
        calc("addition", [1, 2], jan),
        calc("addition", [1, 2], feb),
    ])
    assert stats["first_calculation_at"] == jan
    assert stats["last_calculation_at"] == mar


def test_accepts_a_generator():
    rows = (calc("addition", [i, i]) for i in range(3))
    assert summarize_calculations(rows)["total_calculations"] == 3


def test_summary_fits_the_response_schema():
    stats = summarize_calculations([calc("addition", [1, 2]), calc("modulus", [9, 4])])
    model = CalculationStats(**stats)
    assert model.total_calculations == 2
    assert model.by_type["modulus"] == 1


def test_empty_summary_fits_the_response_schema():
    model = CalculationStats(**summarize_calculations([]))
    assert model.average_operands is None and model.most_used_type is None
