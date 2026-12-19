"""exercise: score walking by distance and stairs by steps, times body weight

PRD §10.16 amendment. Treadmill, Hiking and Rowing machine score km x body
weight; Elliptical scores minutes x 0.14 x body weight; StairMaster scores
steps / 273 x body weight, with a new ``exercise_logs.steps`` column.
Steps are read from notes like "1800 steps". Sessions without them are
estimated from that user's own average pace and marked "(steps est.)".

Revision ID: 0031_cardio_bw_scoring
Revises: 0030_glucose_mmol
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0031_cardio_bw_scoring"
down_revision: str | None = "0030_glucose_mmol"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("exercise_logs", sa.Column("steps", sa.Integer(), nullable=True))
    # Only touch exercises still on the scoring 0026 gave them.
    op.execute(
        "UPDATE exercises SET scoring_type = 'distance' "
        "WHERE name IN ('Treadmill', 'Hiking', 'Rowing machine') AND scoring_type = 'timed'"
    )
    op.execute(
        "UPDATE exercises SET scoring_type = 'timed_bodyweight' "
        "WHERE name = 'Elliptical' AND scoring_type = 'timed'"
    )
    op.execute(
        "UPDATE exercises SET scoring_type = 'steps' "
        "WHERE name = 'StairMaster' AND scoring_type = 'timed'"
    )
    op.execute(
        """
        UPDATE exercise_logs l
        SET steps = substring(l.notes from '([0-9]{1,6}) *steps')::int
        FROM exercises e
        WHERE e.id = l.exercise_id AND e.scoring_type = 'steps'
        """
    )
    op.execute(
        """
        UPDATE exercise_logs l
        SET steps = greatest(1, round(l.duration_minutes * pace.per_minute))::int,
            notes = concat_ws(' ', nullif(l.notes, ''), '(steps est.)')
        FROM (
            SELECT user_id, exercise_id,
                   sum(steps)::numeric / sum(duration_minutes) AS per_minute
            FROM exercise_logs
            WHERE steps IS NOT NULL AND duration_minutes > 0
            GROUP BY user_id, exercise_id
        ) pace
        WHERE pace.user_id = l.user_id AND pace.exercise_id = l.exercise_id
          AND l.steps IS NULL AND l.duration_minutes > 0
        """
    )
    # Anything that can't be rescored (no distance, steps or weight) scores 0
    # rather than keeping minutes, which would not compare with the new scores.
    op.execute(
        """
        UPDATE exercise_logs l
        SET work_score = coalesce(
                CASE e.scoring_type
                    WHEN 'distance' THEN l.distance_km
                    WHEN 'timed_bodyweight' THEN l.duration_minutes * 0.14
                    ELSE l.steps / 273.0
                END * coalesce(l.body_weight_used, u.body_weight), 0),
            body_weight_used = coalesce(l.body_weight_used, u.body_weight)
        FROM exercises e, users u
        WHERE e.id = l.exercise_id AND u.id = l.user_id
          AND e.name IN ('Treadmill', 'Hiking', 'Rowing machine', 'Elliptical', 'StairMaster')
          AND e.scoring_type IN ('distance', 'steps', 'timed_bodyweight')
        """
    )
    # Stored weeks hold old scores; they are rebuilt on next use.
    op.execute("DELETE FROM training_week_summaries")


def downgrade() -> None:
    op.execute(
        """
        UPDATE exercise_logs l
        SET work_score = coalesce(l.duration_minutes, 0)
        FROM exercises e
        WHERE e.id = l.exercise_id
          AND (e.scoring_type IN ('steps', 'timed_bodyweight')
               OR e.name IN ('Treadmill', 'Hiking', 'Rowing machine'))
        """
    )
    op.execute(
        "UPDATE exercises SET scoring_type = 'timed' "
        "WHERE scoring_type IN ('steps', 'timed_bodyweight') "
        "OR name IN ('Treadmill', 'Hiking', 'Rowing machine')"
    )
    op.execute(
        "UPDATE exercise_logs SET notes = nullif(trim(replace(notes, '(steps est.)', '')), '') "
        "WHERE notes LIKE '%(steps est.)%'"
    )
    op.drop_column("exercise_logs", "steps")
    op.execute("DELETE FROM training_week_summaries")
