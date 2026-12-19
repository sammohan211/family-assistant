"""Weekly score trends: is training being maintained, and is it improving?

Strength and cardio scores are summed per ISO week and compared with the last 3
full weeks and a long-term average (the 13 full weeks, ~3 months, before the
week shown). They are kept apart because strength scores are several times
larger and would hide cardio. A separate percentage compares each session with
the user's own 3-month average for the same exercise.

Built live from the logs, so it follows every edit; nothing is stored.
"""

from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.orm import selectinload

from family_assistant.auth.models import User
from family_assistant.exercise.models import ExerciseLog
from family_assistant.exercise.summary import week_start
from family_assistant.exercise.taxonomy import MODALITIES

LONG_WEEKS = 13
RECENT_WEEKS = 3
DIRECTION_WEEKS = 4  # the average is compared with itself this many weeks earlier
WEEK = timedelta(days=7)


def _weekly_average(
    totals: dict[date, float], *, before: date, weeks: int, first: date
) -> float | None:
    """Mean weekly score over the ``weeks`` full weeks before ``before``. Weeks
    off count as zero; weeks before the user's first log don't count."""
    starts = [before - WEEK * n for n in range(1, weeks + 1)]
    starts = [s for s in starts if s >= first]
    return sum(totals.get(s, 0.0) for s in starts) / len(starts) if starts else None


def _vs_usual(logs: list[ExerciseLog], *, start: date) -> int | None:
    """This week's sessions as a percentage of the user's own average for the
    same exercise over the 13 weeks before each session; 100 is the usual."""
    ratios = []
    for log in logs:
        if not start <= log.date < start + WEEK:
            continue
        since = log.date - WEEK * LONG_WEEKS
        earlier = [
            float(other.work_score)
            for other in logs
            if other.exercise_id == log.exercise_id and since <= other.date < log.date
        ]
        if sum(earlier) > 0:
            ratios.append(float(log.work_score) / (sum(earlier) / len(earlier)))
    return round(100 * sum(ratios) / len(ratios)) if ratios else None


def build_score_trend(
    logs: list[ExerciseLog], *, start: date, today: date
) -> dict[str, Any] | None:
    """The trend as of the week starting ``start`` (a Monday), or ``None`` when
    nothing was logged by the end of it. Pure: no DB access."""
    logs = [log for log in logs if log.date < start + WEEK]
    if not logs:
        return None
    first = week_start(min(log.date for log in logs))
    totals: dict[str, dict[date, float]] = {m: defaultdict(float) for m in MODALITIES}
    for log in logs:
        totals[log.exercise.modality][week_start(log.date)] += float(log.work_score)

    series = []
    for modality in MODALITIES:
        weekly = totals[modality]
        current = weekly.get(start, 0.0)
        average = _weekly_average(weekly, before=start, weeks=LONG_WEEKS, first=first)
        earlier = _weekly_average(
            weekly, before=start - WEEK * DIRECTION_WEEKS, weeks=LONG_WEEKS, first=first
        )
        series.append(
            {
                "label": modality.capitalize(),
                "current": round(current),
                "recent": [
                    {"start": start - WEEK * n, "score": round(weekly.get(start - WEEK * n, 0.0))}
                    for n in range(RECENT_WEEKS, 0, -1)
                ],
                "recent_average": _rounded(
                    _weekly_average(weekly, before=start, weeks=RECENT_WEEKS, first=first)
                ),
                "average": _rounded(average),
                "gap": None if average is None else round(current) - round(average),
                "average_change_pct": (
                    round(100 * (average - earlier) / earlier)
                    if average is not None and earlier
                    else None
                ),
                "weeks": [
                    {"start": start - WEEK * n, "score": round(weekly.get(start - WEEK * n, 0.0))}
                    for n in range(LONG_WEEKS, -1, -1)
                ],
            }
        )
    return {
        "in_progress": start + WEEK > today,
        "weeks_averaged": min(LONG_WEEKS, (start - first).days // 7),
        "vs_usual_pct": _vs_usual(logs, start=start),
        "series": series,
    }


def _rounded(value: float | None) -> int | None:
    return None if value is None else round(value)


def get_score_trend(
    db: DbSession, *, user: User, start: date | None = None, today: date | None = None
) -> dict[str, Any] | None:
    today = today or date.today()
    start = week_start(start or today)
    logs = db.scalars(
        select(ExerciseLog)
        .where(ExerciseLog.user_id == user.id, ExerciseLog.date < start + WEEK)
        .options(selectinload(ExerciseLog.exercise))
    ).all()
    return build_score_trend(list(logs), start=start, today=today)
