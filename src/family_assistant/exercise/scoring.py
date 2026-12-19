"""Work-score calculator for exercise logs (PRD Section 10.7).

Pure functions — no DB, no IO. Called by the service layer at write time
and persisted on the ``exercise_logs.work_score`` column so historical
scores stay stable when a user later changes their body weight.

A work score is only meaningful against earlier logs of the *same* exercise
(PRD §10.16) — the scoring types produce incomparable numbers.
"""

from decimal import Decimal

SCORING_TYPES: tuple[str, ...] = (
    "weighted",
    "distance",
    "steps",
    "bodyweight_fraction",
    "weighted_bodyweight",
    "timed",
    "timed_bodyweight",
)

# Stair-machine steps that take about the effort of walking 1 km on the flat.
# Climbing 1 m costs ~18x walking 1 m (ACSM metabolic equations: 1.8 vs 0.1
# ml O2/kg/min per m/min) and a step is ~20.3 cm: 1000 / (0.203 * 18) = ~273.
# Migration 0031 rescored old logs with the same number.
STEPS_PER_KM = Decimal("273")

# Flat-walking km that match one minute of moderate elliptical effort (~5 METs:
# 4 net METs x 3.5 / 0.1 = 140 m). Used where the machine's own distance is not
# comparable between brands.
WALK_KM_PER_MINUTE = Decimal("0.14")


class ScoringInputError(ValueError):
    """Raised when the inputs needed for a given scoring_type are missing."""


def _to_decimal(value: Decimal | int | float | str) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def compute_work_score(
    scoring_type: str,
    *,
    body_weight: Decimal | None,
    bodyweight_fraction: Decimal | None,
    sets: int | None,
    reps: int | None,
    weight: Decimal | None,
    distance_km: Decimal | None,
    duration_minutes: int | None = None,
    steps: int | None = None,
) -> Decimal:
    """Return the work score for one log entry.

    Formulas (PRD §10.7, §10.16):
      - weighted:            weight * reps * sets
      - distance:            distance_km * body_weight
      - steps:               steps / STEPS_PER_KM * body_weight
      - bodyweight_fraction: body_weight * bodyweight_fraction * reps * sets
      - weighted_bodyweight: (body_weight * bodyweight_fraction + weight) * reps * sets
      - timed:               duration_minutes
      - timed_bodyweight:    duration_minutes * WALK_KM_PER_MINUTE * body_weight
    """
    if scoring_type == "weighted":
        if weight is None or reps is None or sets is None:
            raise ScoringInputError("weighted scoring requires weight, reps, and sets")
        return _to_decimal(weight) * _to_decimal(reps) * _to_decimal(sets)

    if scoring_type == "distance":
        if distance_km is None:
            raise ScoringInputError("distance scoring requires distance_km")
        if body_weight is None:
            raise ScoringInputError("distance scoring requires the user's body_weight to be set")
        return _to_decimal(distance_km) * _to_decimal(body_weight)

    if scoring_type == "steps":
        if steps is None:
            raise ScoringInputError("steps scoring requires steps")
        if body_weight is None:
            raise ScoringInputError("steps scoring requires the user's body_weight to be set")
        return _to_decimal(steps) / STEPS_PER_KM * _to_decimal(body_weight)

    if scoring_type == "bodyweight_fraction":
        if reps is None or sets is None:
            raise ScoringInputError("bodyweight_fraction scoring requires reps and sets")
        if body_weight is None:
            raise ScoringInputError(
                "bodyweight_fraction scoring requires the user's body_weight to be set"
            )
        fraction = (
            _to_decimal(bodyweight_fraction)
            if bodyweight_fraction is not None
            else Decimal("1.000")
        )
        return _to_decimal(body_weight) * fraction * _to_decimal(reps) * _to_decimal(sets)

    if scoring_type == "weighted_bodyweight":
        if weight is None or reps is None or sets is None:
            raise ScoringInputError("weighted_bodyweight scoring requires weight, reps, and sets")
        if body_weight is None:
            raise ScoringInputError(
                "weighted_bodyweight scoring requires the user's body_weight to be set"
            )
        fraction = (
            _to_decimal(bodyweight_fraction)
            if bodyweight_fraction is not None
            else Decimal("1.000")
        )
        load = _to_decimal(body_weight) * fraction + _to_decimal(weight)
        return load * _to_decimal(reps) * _to_decimal(sets)

    if scoring_type == "timed":
        if duration_minutes is None:
            raise ScoringInputError("timed scoring requires duration_minutes")
        return _to_decimal(duration_minutes)

    if scoring_type == "timed_bodyweight":
        if duration_minutes is None:
            raise ScoringInputError("timed_bodyweight scoring requires duration_minutes")
        if body_weight is None:
            raise ScoringInputError(
                "timed_bodyweight scoring requires the user's body_weight to be set"
            )
        return _to_decimal(duration_minutes) * WALK_KM_PER_MINUTE * _to_decimal(body_weight)

    raise ScoringInputError(f"Unknown scoring_type: {scoring_type!r}")
