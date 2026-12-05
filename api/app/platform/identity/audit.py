from __future__ import annotations

import uuid
from typing import Any, Optional

from fastapi import Request
from sqlalchemy.orm import Session

from app.db.models.identity import AuditLog


def write_audit(
    db: Session,
    request: Request,
    *,
    action: str,
    resource: str,
    actor_user_id: Optional[str] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> None:
    client = request.client
    db.add(
        AuditLog(
            actor_user_id=uuid.UUID(actor_user_id) if actor_user_id else None,
            action=action,
            resource=resource,
            ip_address=client.host if client else None,
            user_agent=(request.headers.get("user-agent") or "")[:512] or None,
            meta=metadata or {},
        )
    )
    db.commit()