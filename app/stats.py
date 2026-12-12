"""
Usage statistics for a user's calculations.

summarize_calculations() is pure: it takes the calculations (any objects with
`type`, `inputs` and `created_at`) and returns the summary. The
/calculations/stats route loads the rows and calls it; nothing is stored, so the
numbers always match the calculations as they are now, after any edit or delete.
"""
from datetime import datetime
from typing import Any, Dict, Iterable, Optional

from app.schemas.calculation import CalculationType


def summarize_calculations(calculations: Iterable[Any]) -> Dict[str, Any]:
    """
    Summarize a user's calculations.

    Returns a dict with:
    - total_calculations: how many calculations there are
    - total_operands: how many input numbers they use altogether
    - average_operands: total_operands / total_calculations (None if there are none)
    - most_used_type: the type used most often (None if there are none). Equal
      counts go to the type used most recently (its newest created_at); if that
      is equal too, or unknown, to the type listed first in CalculationType
    - by_type: count per type, every type included (0 if unused), in
      CalculationType order
    - first_calculation_at / last_calculation_at: oldest and newest created_at
      (None if there are none)
    """
    by_type = {t.value: 0 for t in CalculationType}
    total = 0
    total_operands = 0
    first_at = None
    last_at = None
    last_used: Dict[str, Any] = {}  # type -> newest created_at of that type

    for calc in calculations:
        total += 1
        # Stored types are always valid; setdefault keeps an unknown one visible.
        by_type[calc.type] = by_type.setdefault(calc.type, 0) + 1
        total_operands += len(calc.inputs or [])
        if calc.created_at is not None:
            if calc.type not in last_used or calc.created_at > last_used[calc.type]:
                last_used[calc.type] = calc.created_at
            if first_at is None or calc.created_at < first_at:
                first_at = calc.created_at
            if last_at is None or calc.created_at > last_at:
                last_at = calc.created_at

    most_used: Optional[str] = None
    if total:
        top_count = max(by_type.values())
        tied = [t for t, count in by_type.items() if count == top_count]
        # Most recently used wins; a type with no known date ranks below any date.
        # max() keeps the first of equal keys, and `tied` is in enum order.
        most_used = max(
            tied,
            key=lambda t: (t in last_used, last_used.get(t) or datetime.min),
        )

    return {
        "total_calculations": total,
        "total_operands": total_operands,
        "average_operands": total_operands / total if total else None,
        "most_used_type": most_used,
        "by_type": by_type,
        "first_calculation_at": first_at,
        "last_calculation_at": last_at,
    }
