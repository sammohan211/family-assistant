"""exercise: count body weight in weighted squats and leg raises

Dumbbell squat and Leg raise move the body as well as the weight, so they score
(body weight x fraction + weight) x reps x sets, with the same fractions as
their unweighted versions. Past logs are rescored.

Revision ID: 0032_weighted_bw_scoring
Revises: 0031_cardio_bw_scoring
Create Date: 2026-12-19
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0032_weighted_bw_scoring"
down_revision: str | None = "0031_cardio_bw_scoring"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE exercises
        SET scoring_type = 'weighted_bodyweight',
            bodyweight_fraction = CASE name WHEN 'Dumbbell squat' THEN 0.650 ELSE 0.400 END
        WHERE name IN ('Dumbbell squat', 'Leg raise') AND scoring_type = 'weighted'
        """
    )
    # Without a body weight the new score can't be computed: 0, not the old scale.
    op.execute(
        """
        UPDATE exercise_logs l
        SET work_score = coalesce(
                (coalesce(l.body_weight_used, u.body_weight) * e.bodyweight_fraction + l.weight)
                * l.reps * l.sets, 0),
            body_weight_used = coalesce(l.body_weight_used, u.body_weight)
        FROM exercises e, users u
        WHERE e.id = l.exercise_id AND u.id = l.user_id
          AND e.scoring_type = 'weighted_bodyweight'
        """
    )
    # Stored weeks hold old scores; they are rebuilt on next use.
    op.execute("DELETE FROM training_week_summaries")


def downgrade() -> None:
    op.execute(
        """
        UPDATE exercise_logs l
        SET work_score = coalesce(l.weight * l.reps * l.sets, 0)
        FROM exercises e
        WHERE e.id = l.exercise_id AND e.scoring_type = 'weighted_bodyweight'
        """
    )
    op.execute(
        "UPDATE exercises SET scoring_type = 'weighted', bodyweight_fraction = 1.000 "
        "WHERE scoring_type = 'weighted_bodyweight'"
    )
    op.execute("DELETE FROM training_week_summaries")
