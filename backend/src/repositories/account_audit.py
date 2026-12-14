"""Account audit application logic."""

from sqlalchemy import text

def audit(connection, action, actor=None, target=None):
    connection.execute(text("INSERT INTO security_audit(actor_id,target_id,action) VALUES (:actor,:target,:action)"),
                       {"actor": actor, "target": target, "action": action})
