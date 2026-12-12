"""Record official creation of an incident from one verified report."""

from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


LINK_RULES = """
    (action = 'link' AND candidate_id IS NOT NULL AND candidate_id <> report_id AND incident_id IS NOT NULL)
    OR (action = 'unlink' AND candidate_id IS NULL AND previous_incident_id IS NOT NULL AND incident_id IS NULL)
"""


def upgrade():
    op.drop_constraint("incident_link_events_action_check", "incident_link_events", type_="check")
    op.drop_constraint("incident_link_events_check", "incident_link_events", type_="check")
    op.create_check_constraint("incident_link_events_membership_check", "incident_link_events", LINK_RULES + """
        OR (action = 'create' AND candidate_id IS NULL AND previous_incident_id IS NULL AND incident_id IS NOT NULL)
    """)


def downgrade():
    op.drop_constraint("incident_link_events_membership_check", "incident_link_events", type_="check")
    op.create_check_constraint("incident_link_events_action_check", "incident_link_events", "action IN ('link', 'unlink')")
    op.create_check_constraint("incident_link_events_check", "incident_link_events", LINK_RULES)
