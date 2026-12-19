"""Data test for migration 0031 (walking by distance, stairs by steps).

Steps the shared test database back to 0030, inserts minute-scored cardio,
upgrades and checks the new scores, then downgrades to check the way back. The
``finally`` block deletes the rows and puts the schema back at head.
"""

from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine

from alembic import command
from alembic.config import Config

ALEMBIC_INI = Path(__file__).resolve().parent.parent / "alembic.ini"
BEFORE = "0030_glucose_mmol"
AFTER = "0031_cardio_bw_scoring"
EMAIL = "migration-0031@example.com"


@pytest.fixture
def alembic_cfg(engine: Engine) -> Iterator[Config]:
    cfg = Config(str(ALEMBIC_INI))
    url = engine.url.render_as_string(hide_password=False)
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.downgrade(cfg, BEFORE)
    try:
        yield cfg
    finally:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM users WHERE email = :email"), {"email": EMAIL})
            conn.execute(text("DELETE FROM exercises"))
        command.upgrade(cfg, "head")


def _rows(engine: Engine, columns: str) -> list[tuple]:
    with engine.connect() as conn:
        return [
            tuple(r) for r in conn.execute(text(f"SELECT {columns} FROM exercise_logs ORDER BY id"))
        ]


def test_rescores_cardio_and_back(engine: Engine, alembic_cfg: Config) -> None:
    with engine.begin() as conn:
        uid = conn.execute(
            text(
                "INSERT INTO users (name, email, password_hash, body_weight) "
                "VALUES ('M', :email, 'x', 200) RETURNING id"
            ),
            {"email": EMAIL},
        ).scalar_one()
        ids = {
            name: conn.execute(
                text(
                    "INSERT INTO exercises (name, region, modality, location, scoring_type) "
                    "VALUES (:name, 'lower', 'cardio', 'gym', 'timed') RETURNING id"
                ),
                {"name": name},
            ).scalar_one()
            for name in ("Treadmill", "Hiking", "StairMaster", "Rowing machine", "Elliptical")
        }
        for name, km, minutes, weight, notes in (
            ("Treadmill", 2.4, 30, 213, None),
            ("Hiking", 5, None, 142, None),  # no duration: scored 0 before
            ("StairMaster", None, 52, 213, "1800 steps"),
            ("StairMaster", None, 10, None, None),  # estimated; profile weight
            ("Rowing machine", 3, 20, 213, None),
            ("Elliptical", 3, 20, 213, None),  # its distance is ignored
        ):
            conn.execute(
                text(
                    "INSERT INTO exercise_logs (user_id, exercise_id, date, distance_km, "
                    "duration_minutes, body_weight_used, notes, work_score) "
                    "VALUES (:uid, :ex, '2026-11-01', :km, :min, :bw, :notes, :score)"
                ),
                {
                    "uid": uid,
                    "ex": ids[name],
                    "km": km,
                    "min": minutes,
                    "bw": weight,
                    "notes": notes,
                    "score": minutes or 0,
                },
            )

    command.upgrade(alembic_cfg, AFTER)
    assert _rows(engine, "steps, notes, work_score") == [
        (None, None, Decimal("511.200")),
        (None, None, Decimal("710.000")),
        (1800, "1800 steps", Decimal("1404.396")),
        (346, "(steps est.)", Decimal("253.480")),
        (None, None, Decimal("639.000")),
        (None, None, Decimal("596.400")),
    ]

    command.downgrade(alembic_cfg, BEFORE)
    assert _rows(engine, "notes, work_score") == [
        (None, Decimal("30.000")),
        (None, Decimal("0.000")),
        ("1800 steps", Decimal("52.000")),
        (None, Decimal("10.000")),
        (None, Decimal("20.000")),
        (None, Decimal("20.000")),
    ]


def test_rescores_dumbbell_squat_and_back(engine: Engine, alembic_cfg: Config) -> None:
    command.upgrade(alembic_cfg, AFTER)
    with engine.begin() as conn:
        uid = conn.execute(
            text(
                "INSERT INTO users (name, email, password_hash, body_weight) "
                "VALUES ('M', :email, 'x', 200) RETURNING id"
            ),
            {"email": EMAIL},
        ).scalar_one()
        for name in ("Dumbbell squat", "Leg press"):
            conn.execute(
                text(
                    "WITH e AS (INSERT INTO exercises (name, region, modality, location, "
                    "scoring_type) VALUES (:name, 'lower', 'strength', 'both', 'weighted') "
                    "RETURNING id) INSERT INTO exercise_logs (user_id, exercise_id, date, sets, "
                    "reps, weight, body_weight_used, work_score) "
                    "SELECT :uid, id, '2026-10-08', 2, 7, 30, 213, 420 FROM e"
                ),
                {"name": name, "uid": uid},
            )

    command.upgrade(alembic_cfg, "0032_weighted_bw_scoring")
    assert _rows(engine, "work_score") == [(Decimal("2358.300"),), (Decimal("420.000"),)]

    command.downgrade(alembic_cfg, AFTER)
    assert _rows(engine, "work_score") == [(Decimal("420.000"),), (Decimal("420.000"),)]
