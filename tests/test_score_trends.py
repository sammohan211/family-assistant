"""Weekly score trend tests: averages, direction, and where they are shown."""

from datetime import date, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from family_assistant.auth.models import User
from family_assistant.exercise.models import Exercise, ExerciseLog
from family_assistant.exercise.services import create_exercise, create_log
from family_assistant.exercise.trends import build_score_trend

START = date(2026, 12, 14)  # a Monday
TODAY = date(2026, 12, 19)


def _log(exercise: Exercise, weeks_ago: int, score: int) -> ExerciseLog:
    return ExerciseLog(
        exercise=exercise,
        exercise_id=exercise.id,
        date=START - timedelta(weeks=weeks_ago),
        work_score=Decimal(score),
    )


CURL = Exercise(id=1, name="Curl", modality="strength")
WALK = Exercise(id=2, name="Walk", modality="cardio")


def test_no_logs_means_no_trend() -> None:
    assert build_score_trend([], start=START, today=TODAY) is None


def test_averages_count_weeks_off_and_exclude_the_current_week() -> None:
    logs = [_log(CURL, n, 1300) for n in (20, 13, 3, 1)] + [_log(CURL, 0, 2600), _log(WALK, 1, 130)]
    trend = build_score_trend(logs, start=START, today=TODAY)
    assert trend is not None
    strength, cardio = trend["series"]
    assert strength["current"] == 2600
    assert [w["score"] for w in strength["recent"]] == [1300, 0, 1300]
    assert strength["recent_average"] == 867  # 2600 / 3
    assert strength["average"] == 300  # weeks 13, 3 and 1: 3900 / 13; week 20 is too old
    assert strength["gap"] == 2300
    assert (cardio["current"], cardio["average"], cardio["gap"]) == (0, 10, -10)
    assert len(strength["weeks"]) == 14
    assert trend["in_progress"] is True
    assert trend["weeks_averaged"] == 13


def test_short_history_is_not_diluted_by_weeks_before_the_first_log() -> None:
    trend = build_score_trend([_log(CURL, 2, 1000), _log(CURL, 1, 500)], start=START, today=TODAY)
    assert trend is not None
    strength = trend["series"][0]
    assert strength["average"] == 750
    assert strength["average_change_pct"] is None
    assert trend["weeks_averaged"] == 2

    first_week = build_score_trend([_log(CURL, 0, 1000)], start=START, today=TODAY)
    assert first_week is not None
    assert first_week["series"][0]["average"] is None
    assert first_week["series"][0]["gap"] is None


def test_direction_compares_the_average_with_four_weeks_ago() -> None:
    logs = [_log(CURL, n, 1000) for n in range(5, 25)] + [_log(CURL, n, 2300) for n in range(1, 5)]
    trend = build_score_trend(logs, start=START, today=TODAY)
    assert trend is not None
    # (9 x 1000 + 4 x 2300) / 13 = 1400, up from 1000
    assert trend["series"][0]["average"] == 1400
    assert trend["series"][0]["average_change_pct"] == 40


def test_vs_usual_compares_each_exercise_with_itself() -> None:
    logs = [_log(CURL, 2, 1000), _log(CURL, 0, 1200), _log(WALK, 2, 100), _log(WALK, 0, 80)]
    trend = build_score_trend(logs, start=START, today=TODAY)
    assert trend is not None
    assert trend["vs_usual_pct"] == 100  # 120% and 80%


def test_shown_on_dashboard_and_weekly_page(
    authenticated_client: TestClient, db_session: Session, seeded_user: User
) -> None:
    assert 'id="scores"' not in authenticated_client.get("/exercise/weekly").text

    curl = create_exercise(
        db_session, name="Curl", region="upper", primary_muscles=["biceps"], scoring_type="weighted"
    )
    today = date.today()
    for day, weight in ((today, "50"), (today - timedelta(weeks=1), "40")):
        create_log(
            db_session,
            user=seeded_user,
            exercise=curl,
            entry_date=day,
            sets=3,
            reps=10,
            weight=Decimal(weight),
            distance_km=None,
            duration_minutes=None,
            notes=None,
        )
    dashboard = authenticated_client.get("/dashboard").text
    assert "Strength 1,500 · Cardio 0" in dashboard
    assert "3-month average 1,200" in dashboard

    weekly = authenticated_client.get("/exercise/weekly").text
    assert 'id="scores"' in weekly
    assert "300 above average" in weekly
    assert "125%" in weekly
    last_week = (today - timedelta(weeks=1)).isoformat()
    assert authenticated_client.get(f"/exercise/weekly?week={last_week}").status_code == 200
