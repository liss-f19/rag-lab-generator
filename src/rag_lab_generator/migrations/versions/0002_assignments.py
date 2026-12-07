"""Assignments, sections, claims, claim evidence; passwords; generation jobs.

Follows the planned schema (Stage 2, Section 9) with these differences:
assignments also store title, the evidence snapshot shown to the model,
validation issues and generation metadata; claims keep their position;
claim_evidence keeps the evidence label and its chunk_id is nullable with
ON DELETE SET NULL, so a re-indexed source is shown as unresolved (NFR-10).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-06
"""

# Alembic's file and variable names are fixed.
# pylint: disable=invalid-name

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NOW = sa.text("CURRENT_TIMESTAMP")
OLD_JOB_TYPES = "job_type IN ('document_ingestion', 'course_indexing', 'retrieval')"
NEW_JOB_TYPES = (
    "job_type IN ('document_ingestion', 'course_indexing', 'retrieval', "
    "'assignment_generation')"
)


def _timestamp(name: str) -> sa.Column:
    return sa.Column(
        name, sa.DateTime(timezone=True), nullable=False, server_default=NOW
    )


def upgrade() -> None:
    op.add_column("users", sa.Column("password_hash", sa.String(256), nullable=True))
    op.drop_constraint("ck_background_jobs_type", "background_jobs", type_="check")
    op.create_check_constraint(
        "ck_background_jobs_type", "background_jobs", NEW_JOB_TYPES
    )

    op.create_table(
        "assignments",
        sa.Column("assignment_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "course_id",
            sa.String(64),
            sa.ForeignKey("courses.course_id"),
            nullable=False,
        ),
        sa.Column(
            "owner_id", sa.Uuid(), sa.ForeignKey("users.user_id"), nullable=False
        ),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column(
            "validation_status",
            sa.String(16),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column("retrieval_architecture", sa.String(20), nullable=False),
        sa.Column("configuration", JSONB(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column(
            "evidence", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
        sa.Column(
            "issues", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
        sa.Column(
            "generation", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.CheckConstraint(
            "mode IN ('official', 'practice')", name="ck_assignments_mode"
        ),
        sa.CheckConstraint(
            "status IN ('generating', 'complete', 'incomplete', 'failed')",
            name="ck_assignments_status",
        ),
        sa.CheckConstraint(
            "validation_status IN ('pending', 'passed', 'blocked')",
            name="ck_assignments_validation_status",
        ),
        sa.CheckConstraint(
            "retrieval_architecture IN ('vector', 'hybrid', 'lightrag', 'graphrag')",
            name="ck_assignments_architecture",
        ),
        sa.CheckConstraint(
            "status <> 'complete' OR validation_status = 'passed'",
            name="ck_assignments_complete_passed",
        ),
        sa.CheckConstraint(
            "status <> 'incomplete' OR validation_status = 'blocked'",
            name="ck_assignments_incomplete_blocked",
        ),
    )
    op.create_index(
        "idx_assignments_owner_created", "assignments", ["owner_id", "created_at"]
    )

    op.create_table(
        "assignment_sections",
        sa.Column("section_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "assignment_id",
            sa.Uuid(),
            sa.ForeignKey("assignments.assignment_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("section_key", sa.String(32), nullable=False),
        sa.Column(
            "position", sa.Integer(), nullable=False, server_default=sa.text("0")
        ),
        sa.Column("content", JSONB(), nullable=False),
        _timestamp("updated_at"),
        sa.CheckConstraint(
            "section_key IN ('title', 'prerequisites', 'objectives', "
            "'environment_and_tools', 'tasks', 'submission_requirements', "
            "'assessment_rubric')",
            name="ck_assignment_sections_key",
        ),
        sa.CheckConstraint("position >= 0", name="ck_assignment_sections_position"),
        sa.UniqueConstraint(
            "assignment_id",
            "section_key",
            "position",
            name="uq_assignment_sections_slot",
        ),
    )
    op.create_index(
        "idx_assignment_sections_assignment",
        "assignment_sections",
        ["assignment_id", "section_key", "position"],
    )

    op.create_table(
        "generated_claims",
        sa.Column("claim_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "section_id",
            sa.Uuid(),
            sa.ForeignKey("assignment_sections.section_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "position", sa.Integer(), nullable=False, server_default=sa.text("0")
        ),
        sa.Column("claim_text", sa.Text(), nullable=False),
        sa.Column("claim_type", sa.String(32), nullable=False),
        sa.Column("support_status", sa.String(16), nullable=False),
        sa.Column(
            "is_mandatory",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        _timestamp("created_at"),
        sa.CheckConstraint(
            "claim_type IN ('technical', 'mandatory_requirement', 'other')",
            name="ck_generated_claims_type",
        ),
        sa.CheckConstraint(
            "support_status IN ('pending', 'supported', 'contradicted', 'unsupported')",
            name="ck_generated_claims_support",
        ),
    )
    op.create_index("idx_claims_section", "generated_claims", ["section_id"])

    op.create_table(
        "claim_evidence",
        sa.Column("evidence_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "claim_id",
            sa.Uuid(),
            sa.ForeignKey("generated_claims.claim_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "chunk_id",
            sa.Uuid(),
            sa.ForeignKey("document_chunks.chunk_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("evidence_label", sa.String(16), nullable=False),
        sa.Column(
            "relation",
            sa.String(16),
            nullable=False,
            server_default=sa.text("'supports'"),
        ),
        sa.CheckConstraint(
            "relation IN ('supports', 'contradicts', 'context')",
            name="ck_claim_evidence_relation",
        ),
        sa.UniqueConstraint(
            "claim_id", "evidence_label", "relation", name="uq_claim_evidence_link"
        ),
    )
    op.create_index("idx_claim_evidence_chunk", "claim_evidence", ["chunk_id"])


def downgrade() -> None:
    for table in (
        "claim_evidence",
        "generated_claims",
        "assignment_sections",
        "assignments",
    ):
        op.drop_table(table)
    op.execute("DELETE FROM background_jobs WHERE job_type = 'assignment_generation'")
    op.drop_constraint("ck_background_jobs_type", "background_jobs", type_="check")
    op.create_check_constraint(
        "ck_background_jobs_type", "background_jobs", OLD_JOB_TYPES
    )
    op.drop_column("users", "password_hash")
