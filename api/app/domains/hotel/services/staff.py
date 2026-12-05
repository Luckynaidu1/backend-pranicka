from __future__ import annotations

import re
import secrets
import uuid
from datetime import datetime, timezone
from typing import Any, Literal, Optional

from sqlalchemy import and_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.crypto.payload_encryption import maybe_attach_payload_key
from app.domains.hotel.services.errors import HotelConflictError, HotelNotFoundError, HotelValidationError
from app.db.models.hotel import HotelEmployee, HotelProperty, HotelStaffRole
from app.services.passwords import hash_password, verify_password
from app.platform.identity.auth.service import sign_access_token

BUILTIN_STAFF_ROLES = (
    {"externalId": "reception", "label": "Reception", "description": "Front desk and guest check-in"},
    {"externalId": "housekeeping", "label": "Housekeeping", "description": "Room cleaning and turndown"},
    {"externalId": "kitchen", "label": "Kitchen", "description": "Food prep and in-room dining orders"},
    {"externalId": "manager", "label": "Manager", "description": "Property operations lead"},
)

_KITCHEN_MISSPELLINGS = frozenset(
    {
        "kitchan",
        "kichen",
        "kitcken",
        "kithen",
        "kitchne",
        "kicthen",
        "kitcchen",
        "kithcen",
    }
)

PortalRole = Literal["admin", "reception", "kitchen", "housekeeping"]


def _slugify_label(label: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", label.strip().lower()).strip("-")
    return slug or "role"


def _map_staff_role(row: HotelStaffRole) -> dict:
    return {
        "id": row.external_id,
        "label": row.label,
        "description": row.description,
        "builtin": row.builtin,
    }


def ensure_default_hotel_staff_roles(db: Session, organization_id: uuid.UUID) -> None:
    existing_ids = set(
        db.scalars(
            select(HotelStaffRole.external_id).where(HotelStaffRole.organization_id == organization_id)
        ).all()
    )
    added = False
    for role in BUILTIN_STAFF_ROLES:
        if role["externalId"] in existing_ids:
            continue
        db.add(
            HotelStaffRole(
                organization_id=organization_id,
                external_id=role["externalId"],
                label=role["label"],
                description=role["description"],
                builtin=True,
            )
        )
        added = True
    if added:
        db.commit()


def _repair_kitchen_role_spelling(db: Session, organization_id: uuid.UUID) -> None:
    """Fix common Kitchen typos and fold duplicate custom Kitchen rows into the built-in role."""
    rows = list(
        db.scalars(select(HotelStaffRole).where(HotelStaffRole.organization_id == organization_id)).all()
    )
    kitchen = next((r for r in rows if r.external_id == "kitchen"), None)
    if not kitchen:
        return

    changed = False
    if kitchen.label != "Kitchen":
        kitchen.label = "Kitchen"
        changed = True

    for row in rows:
        if row.id == kitchen.id:
            continue
        normalized = row.label.strip().lower()
        if normalized in _KITCHEN_MISSPELLINGS or normalized == "kitchen":
            employees = db.scalars(
                select(HotelEmployee).where(HotelEmployee.staff_role_id == row.id)
            ).all()
            for emp in employees:
                emp.staff_role_id = kitchen.id
                changed = True
            db.delete(row)
            changed = True

    if changed:
        db.commit()


def list_staff_roles(db: Session, organization_id: uuid.UUID) -> list[dict]:
    ensure_default_hotel_staff_roles(db, organization_id)
    _repair_kitchen_role_spelling(db, organization_id)
    rows = db.scalars(select(HotelStaffRole).where(HotelStaffRole.organization_id == organization_id)).all()
    mapped = [_map_staff_role(r) for r in rows]
    return sorted(mapped, key=lambda r: (not r["builtin"], r["label"]))


def create_staff_role(db: Session, organization_id: uuid.UUID, input: dict[str, Any]) -> dict:
    ensure_default_hotel_staff_roles(db, organization_id)
    label = str(input["label"]).strip()
    normalized = label.lower()
    existing = db.scalars(
        select(HotelStaffRole).where(HotelStaffRole.organization_id == organization_id)
    ).all()
    if any(r.label.lower() == normalized for r in existing):
        raise HotelConflictError("A role with this name already exists.")
    if any(r["label"].lower() == normalized for r in BUILTIN_STAFF_ROLES):
        raise HotelConflictError("This role name is reserved for a built-in role.")

    external_id = f"role-{_slugify_label(label)}-{secrets.token_hex(4)}"
    row = HotelStaffRole(
        organization_id=organization_id,
        external_id=external_id,
        label=label,
        description=(input.get("description") or "").strip() or None,
        builtin=False,
    )
    db.add(row)
    try:
        db.commit()
        db.refresh(row)
    except IntegrityError as exc:
        db.rollback()
        raise HotelConflictError("A role with this name already exists.") from exc
    return _map_staff_role(row)


def portal_role_for_staff_role(role_external_id: str, role_label: str) -> PortalRole:
    key = f"{role_external_id} {role_label}".lower()
    if "manager" in key or "admin" in key:
        return "admin"
    if "kitchen" in key or "chef" in key or "cook" in key:
        return "kitchen"
    if "housekeeping" in key or "clean" in key:
        return "housekeeping"
    return "reception"


def _select_employees(db: Session, organization_id: uuid.UUID):
    return db.execute(
        select(HotelEmployee, HotelProperty.external_id, HotelStaffRole.external_id, HotelStaffRole.label)
        .join(HotelProperty, HotelEmployee.property_id == HotelProperty.id)
        .join(HotelStaffRole, HotelEmployee.staff_role_id == HotelStaffRole.id)
        .where(HotelEmployee.organization_id == organization_id)
    ).all()


def _map_employee(
    employee: HotelEmployee,
    property_external_id: str,
    role_external_id: str,
    role_label: str,
) -> dict:
    perms = employee.permissions if isinstance(employee.permissions, list) else []
    perms = [p for p in perms if isinstance(p, str)]
    return {
        "id": employee.external_id,
        "fullName": employee.full_name,
        "firstName": employee.first_name,
        "lastName": employee.last_name,
        "phone": employee.phone,
        "email": employee.email,
        "username": employee.username,
        "company": employee.company,
        "hotelId": property_external_id,
        "propertyId": property_external_id,
        "role": role_external_id,
        "roleLabel": role_label,
        "permissions": perms,
        "status": "off" if employee.status == "off" else "active",
    }


def list_employees(db: Session, organization_id: uuid.UUID) -> list[dict]:
    return [
        _map_employee(emp, prop_ext, role_ext, role_label)
        for emp, prop_ext, role_ext, role_label in _select_employees(db, organization_id)
    ]


def get_employee(db: Session, organization_id: uuid.UUID, employee_id: str) -> dict:
    for emp, prop_ext, role_ext, role_label in _select_employees(db, organization_id):
        if emp.external_id == employee_id:
            return _map_employee(emp, prop_ext, role_ext, role_label)
    raise HotelNotFoundError("Employee not found.")


def employee_login(
    db: Session,
    settings: Settings,
    username: str,
    password: str,
    *,
    organization_id: Optional[str] = None,
) -> Optional[dict]:
    uname = username.strip().lower()
    stmt = (
        select(HotelEmployee, HotelProperty.external_id, HotelStaffRole.external_id, HotelStaffRole.label)
        .join(HotelProperty, HotelEmployee.property_id == HotelProperty.id)
        .join(HotelStaffRole, HotelEmployee.staff_role_id == HotelStaffRole.id)
        .where(HotelEmployee.username == uname)
    )
    if organization_id and organization_id.strip():
        try:
            org_uuid = uuid.UUID(organization_id.strip())
        except ValueError:
            return None
        stmt = stmt.where(HotelEmployee.organization_id == org_uuid)
    rows = db.execute(stmt).all()
    matches: list[tuple] = []
    for emp, prop_ext, role_ext, role_label in rows:
        if emp.status != "active":
            continue
        if not verify_password(password, emp.password_hash, settings):
            continue
        matches.append((emp, prop_ext, role_ext, role_label))
    if len(matches) > 1 and not (organization_id and organization_id.strip()):
        raise HotelValidationError(
            "This username exists in more than one organization. "
            "Sign in from your hotel portal link or provide organizationId."
        )
    for emp, prop_ext, role_ext, role_label in matches:
        portal = portal_role_for_staff_role(role_ext, role_label)
        # Staff accounts have no refresh cookie; access JWT lives until refresh TTL or explicit logout.
        staff_ttl = settings.JWT_REFRESH_TTL_SECONDS
        access = sign_access_token(
            settings,
            sub=str(emp.id),
            org=str(emp.organization_id),
            role="org_admin" if portal == "admin" else "operator",
            product="hotel",
            ttl_seconds=staff_ttl,
            extra_claims={"principal": "hotel_employee", "hotelPropertyId": prop_ext},
        )
        return maybe_attach_payload_key(
            settings,
            {
                "accessToken": access,
                "expiresIn": staff_ttl,
                "user": {
                    "id": emp.external_id,
                    "email": emp.email,
                    "username": emp.username,
                    "fullName": emp.full_name,
                    "role": role_ext,
                    "roleLabel": role_label,
                    "portalRole": portal,
                    "hotelId": prop_ext,
                    "organizationId": str(emp.organization_id),
                },
            },
            sub=str(emp.id),
            org=str(emp.organization_id),
            product="hotel",
        )
    return None


def create_employee(db: Session, settings: Settings, organization_id: uuid.UUID, body: dict[str, Any]) -> dict:
    ensure_default_hotel_staff_roles(db, organization_id)
    prop = db.scalars(
        select(HotelProperty).where(
            and_(
                HotelProperty.organization_id == organization_id,
                HotelProperty.external_id == body["branchId"],
            )
        ).limit(1)
    ).first()
    if not prop:
        raise HotelNotFoundError(
            "Branch (property) not found. Open the dashboard once to sync properties, then try again."
        )
    role = db.scalars(
        select(HotelStaffRole).where(
            and_(HotelStaffRole.organization_id == organization_id, HotelStaffRole.external_id == body["roleId"])
        ).limit(1)
    ).first()
    if not role:
        raise HotelNotFoundError("Selected role not found.")

    email = str(body["email"]).strip().lower()
    username = str(body["username"]).strip().lower()
    existing = db.scalars(select(HotelEmployee).where(HotelEmployee.organization_id == organization_id)).all()
    if any(e.email.lower() == email for e in existing):
        raise HotelConflictError("An employee with this email already exists.")
    if any(e.username.lower() == username for e in existing):
        raise HotelConflictError("An employee with this username already exists.")

    first = str(body["firstName"]).strip()
    last = str(body["lastName"]).strip()
    row = HotelEmployee(
        organization_id=organization_id,
        property_id=prop.id,
        staff_role_id=role.id,
        external_id=f"emp-{secrets.token_hex(4)}",
        first_name=first,
        last_name=last,
        full_name=f"{first} {last}".strip(),
        phone=str(body.get("phone", "")).strip(),
        email=email,
        username=username,
        password_hash=hash_password(str(body["password"]), settings),
        company=(body.get("company") or "").strip() or None,
        permissions=body.get("permissions") or [],
        status=body.get("status") or "active",
    )
    db.add(row)
    try:
        db.commit()
        db.refresh(row)
    except IntegrityError as exc:
        db.rollback()
        raise HotelConflictError("An employee with this email or username already exists.") from exc
    return _map_employee(row, prop.external_id, role.external_id, role.label)


def update_employee(
    db: Session,
    settings: Settings,
    organization_id: uuid.UUID,
    employee_id: str,
    body: dict[str, Any],
    *,
    auth_user_id: Optional[str] = None,
    auth_role: Optional[str] = None,
) -> dict:
    current = None
    for emp, prop_ext, role_ext, role_label in _select_employees(db, organization_id):
        if emp.external_id == employee_id:
            current = (emp, prop_ext, role_ext, role_label)
            break
    if not current:
        raise HotelNotFoundError("Employee not found.")
    emp, prop_ext, role_ext, role_label = current

    if body.get("status") is not None:
        if auth_role == "operator":
            raise HotelValidationError("Only managers can activate or deactivate employees.")
        if auth_user_id and str(emp.id) == auth_user_id:
            raise HotelValidationError("You cannot change your own account status.")

    patch: dict[str, Any] = {}
    if "firstName" in body:
        patch["first_name"] = str(body["firstName"]).strip()
    if "lastName" in body:
        patch["last_name"] = str(body["lastName"]).strip()
    if "firstName" in body or "lastName" in body:
        first = patch.get("first_name", emp.first_name)
        last = patch.get("last_name", emp.last_name)
        patch["full_name"] = f"{first} {last}".strip()
    if "phone" in body:
        patch["phone"] = str(body["phone"]).strip()
    if "email" in body:
        patch["email"] = str(body["email"]).strip().lower()
    if "username" in body:
        patch["username"] = str(body["username"]).strip().lower()
    if "company" in body:
        patch["company"] = str(body["company"]).strip() or None
    if "permissions" in body:
        patch["permissions"] = body["permissions"]
    if "status" in body:
        patch["status"] = body["status"]
    if body.get("password"):
        patch["password_hash"] = hash_password(str(body["password"]), settings)
    if body.get("branchId"):
        prop = db.scalars(
            select(HotelProperty).where(
                and_(HotelProperty.organization_id == organization_id, HotelProperty.external_id == body["branchId"])
            ).limit(1)
        ).first()
        if not prop:
            raise HotelNotFoundError("Branch (property) not found.")
        patch["property_id"] = prop.id
        prop_ext = prop.external_id
    if body.get("roleId"):
        role = db.scalars(
            select(HotelStaffRole).where(
                and_(HotelStaffRole.organization_id == organization_id, HotelStaffRole.external_id == body["roleId"])
            ).limit(1)
        ).first()
        if not role:
            raise HotelNotFoundError("Selected role not found.")
        patch["staff_role_id"] = role.id
        role_ext, role_label = role.external_id, role.label

    next_email = patch.get("email", emp.email).lower()
    next_username = patch.get("username", emp.username).lower()
    for other in db.scalars(select(HotelEmployee).where(HotelEmployee.organization_id == organization_id)).all():
        if other.external_id == employee_id:
            continue
        if other.email.lower() == next_email:
            raise HotelConflictError("An employee with this email already exists.")
        if other.username.lower() == next_username:
            raise HotelConflictError("An employee with this username already exists.")

    if not patch:
        raise HotelValidationError("No valid fields to update.")

    patch["updated_at"] = datetime.now(timezone.utc)
    for key, val in patch.items():
        setattr(emp, key, val)
    try:
        db.commit()
        db.refresh(emp)
    except IntegrityError as exc:
        db.rollback()
        raise HotelConflictError("An employee with this email or username already exists.") from exc
    return _map_employee(emp, prop_ext, role_ext, role_label)


def set_employee_status(
    db: Session,
    settings: Settings,
    organization_id: uuid.UUID,
    employee_id: str,
    status: Literal["active", "off"],
    *,
    auth_user_id: Optional[str] = None,
    auth_role: Optional[str] = None,
) -> dict:
    if auth_role == "operator":
        raise HotelValidationError("Only managers can activate or deactivate employees.")
    if auth_role == "viewer":
        raise HotelValidationError("Insufficient permissions.")
    emp_row = db.scalars(
        select(HotelEmployee).where(
            and_(HotelEmployee.organization_id == organization_id, HotelEmployee.external_id == employee_id)
        ).limit(1)
    ).first()
    if not emp_row:
        raise HotelNotFoundError("Employee not found.")
    if auth_user_id and str(emp_row.id) == auth_user_id:
        raise HotelValidationError("You cannot change your own account status.")
    return update_employee(
        db,
        settings,
        organization_id,
        employee_id,
        {"status": status},
        auth_user_id=auth_user_id,
        auth_role=auth_role,
    )