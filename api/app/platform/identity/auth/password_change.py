from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.core.auth.deps import AuthContext
from app.core.config import Settings
from app.db.models.hotel import HotelEmployee
from app.db.models.identity import PlatformUser
from app.infrastructure.security.passwords import verify_password
from app.platform.identity.auth.password_reset import apply_password_to_all_accounts


def change_password_for_auth(
    db: Session,
    settings: Settings,
    auth: AuthContext,
    *,
    current_password: str,
    new_password: str,
) -> None:
    if len(new_password) < 12:
        raise ValueError("Password must be at least 12 characters.")

    if auth.principal == "hotel_employee":
        emp_id = uuid.UUID(auth.user_id)
        emp = db.get(HotelEmployee, emp_id)
        if not emp or emp.status != "active" or str(emp.organization_id) != auth.organization_id:
            raise ValueError("Account not found.")
        if not verify_password(current_password, emp.password_hash, settings):
            raise ValueError("Current password is incorrect.")
        apply_password_to_all_accounts(db, settings, emp.email.lower(), new_password)
        return

    user_id = uuid.UUID(auth.user_id)
    user = db.get(PlatformUser, user_id)
    if not user or str(user.organization_id) != auth.organization_id:
        raise ValueError("Account not found.")
    if not verify_password(current_password, user.password_hash, settings):
        raise ValueError("Current password is incorrect.")
    apply_password_to_all_accounts(db, settings, user.email.lower(), new_password)