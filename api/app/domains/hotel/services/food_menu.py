"""Property food menu — Postgres JSON rows (matches hotel app HotelMenuRow shape)."""
from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timezone
from typing import Any, Literal, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.hotel import HotelProperty, HotelPropertyFoodMenu

MenuServiceSlot = Literal["all_day", "lunch", "tiffin", "dinner", "snacks"]

DEFAULT_MENU_CATEGORY_NAME = "Main menu"

_DEFAULT_PRESETS: list[dict[str, Any]] = [
    {"slot": "lunch", "defaultName": "Starter", "timeFrom": "11:30", "timeTo": "15:00", "sortOrder": 1},
    {"slot": "dinner", "defaultName": "Main course", "timeFrom": "12:00", "timeTo": "23:00", "sortOrder": 2},
    {"slot": "tiffin", "defaultName": "Snacks", "timeFrom": "16:00", "timeTo": "22:00", "sortOrder": 3},
    {"slot": "snacks", "defaultName": "Dessert", "timeFrom": "14:00", "timeTo": "23:00", "sortOrder": 4},
    {"slot": "all_day", "defaultName": "Beverages", "timeFrom": "00:00", "timeTo": "23:59", "sortOrder": 5},
]


def _uid() -> str:
    return f"mn-{secrets.token_hex(4)}"


def _preset(slot: str) -> dict[str, Any]:
    for p in _DEFAULT_PRESETS:
        if p["slot"] == slot:
            return p
    return _DEFAULT_PRESETS[0]


def _normalize_rows(hotel_id: str, rows: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for raw in rows:
        if not isinstance(raw, dict):
            continue
        row = dict(raw)
        row["hotelId"] = hotel_id
        out.append(row)
    return out


def _menu_category_row(hotel_id: str, name: str, *, sort_order: int = 0) -> dict[str, Any]:
    return {
        "id": _uid(),
        "hotelId": hotel_id,
        "kind": "menu_category",
        "parentId": None,
        "name": name,
        "sortOrder": sort_order,
        "description": None,
        "price": None,
        "veg": None,
        "available": None,
        "serviceSlot": None,
        "timeFrom": None,
        "timeTo": None,
    }


def _first_menu_category_id(rows: list[dict[str, Any]]) -> Optional[str]:
    for r in rows:
        if r.get("kind") == "menu_category":
            return str(r.get("id"))
    return None


def _ensure_menu_categories(hotel_id: str, rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], bool]:
    menus = [r for r in rows if r.get("kind") == "menu_category"]
    changed = False
    if not menus:
        rows = [*rows, _menu_category_row(hotel_id, DEFAULT_MENU_CATEGORY_NAME)]
        changed = True
    menu_id = _first_menu_category_id(rows)
    if not menu_id:
        return rows, changed
    out: list[dict[str, Any]] = []
    for r in rows:
        if r.get("kind") == "category" and not r.get("parentId"):
            row = dict(r)
            row["parentId"] = menu_id
            out.append(row)
            changed = True
        else:
            out.append(r)
    return out, changed


def _ensure_default_categories(hotel_id: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if any(r.get("kind") == "category" for r in rows):
        return rows
    menu_id = _first_menu_category_id(rows)
    if not menu_id:
        return rows
    added: list[dict[str, Any]] = []
    for p in _DEFAULT_PRESETS:
        added.append(
            {
                "id": _uid(),
                "hotelId": hotel_id,
                "kind": "category",
                "parentId": menu_id,
                "name": p["defaultName"],
                "sortOrder": p["sortOrder"],
                "description": None,
                "price": None,
                "veg": None,
                "available": None,
                "serviceSlot": p["slot"],
                "timeFrom": p["timeFrom"],
                "timeTo": p["timeTo"],
            }
        )
    return rows + added


def _load_menu_record(db: Session, prop: HotelProperty) -> HotelPropertyFoodMenu:
    row = db.get(HotelPropertyFoodMenu, prop.id)
    if row:
        return row
    row = HotelPropertyFoodMenu(
        property_id=prop.id,
        organization_id=prop.organization_id,
        rows=[],
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def get_property_menu_rows(db: Session, prop: HotelProperty) -> list[dict[str, Any]]:
    record = _load_menu_record(db, prop)
    hotel_id = prop.external_id
    rows = _normalize_rows(hotel_id, record.rows if isinstance(record.rows, list) else [])
    rows = [r for r in rows if r.get("hotelId") == hotel_id]
    rows, menu_changed = _ensure_menu_categories(hotel_id, rows)
    rows = _ensure_default_categories(hotel_id, rows)
    if menu_changed or rows != (record.rows if isinstance(record.rows, list) else []):
        record.rows = rows
        record.updated_at = datetime.now(timezone.utc)
        db.commit()
    return rows


def replace_property_menu_rows(db: Session, prop: HotelProperty, rows: list[Any]) -> list[dict[str, Any]]:
    record = _load_menu_record(db, prop)
    normalized = _normalize_rows(prop.external_id, rows)
    record.rows = normalized
    record.updated_at = datetime.now(timezone.utc)
    db.commit()
    return get_property_menu_rows(db, prop)


def create_menu_menu_category(db: Session, prop: HotelProperty, payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows = get_property_menu_rows(db, prop)
    name = str(payload.get("name") or "").strip()
    if len(name) < 2:
        raise ValueError("Menu category name is too short")
    row = _menu_category_row(
        prop.external_id,
        name,
        sort_order=int(datetime.now().timestamp() * 1000) % 1_000_000,
    )
    return replace_property_menu_rows(db, prop, rows + [row])


def create_menu_category(db: Session, prop: HotelProperty, payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows = get_property_menu_rows(db, prop)
    slot = str(payload.get("serviceSlot") or "all_day")
    preset = _preset(slot)
    menu_category_id = str(payload.get("menuCategoryId") or "").strip() or _first_menu_category_id(rows)
    if not menu_category_id:
        raise ValueError("menuCategoryId is required")
    category = {
        "id": _uid(),
        "hotelId": prop.external_id,
        "kind": "category",
        "parentId": menu_category_id,
        "name": str(payload.get("categoryName") or preset["defaultName"]).strip(),
        "sortOrder": int(datetime.now().timestamp() * 1000) % 1_000_000,
        "description": None,
        "price": None,
        "veg": None,
        "available": None,
        "serviceSlot": slot,
        "timeFrom": payload.get("timeFrom") or preset["timeFrom"],
        "timeTo": payload.get("timeTo") or preset["timeTo"],
    }
    return replace_property_menu_rows(db, prop, rows + [category])


def create_menu_entry(db: Session, prop: HotelProperty, payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows = get_property_menu_rows(db, prop)
    slot = str(payload.get("serviceSlot") or "all_day")
    preset = _preset(slot)
    menu_category_id = _first_menu_category_id(rows)
    category_id = _uid()
    category = {
        "id": category_id,
        "hotelId": prop.external_id,
        "kind": "category",
        "parentId": menu_category_id,
        "name": str(payload.get("categoryName") or "").strip(),
        "sortOrder": int(datetime.now().timestamp() * 1000) % 1_000_000,
        "description": None,
        "price": None,
        "veg": None,
        "available": None,
        "serviceSlot": slot,
        "timeFrom": payload.get("timeFrom") or preset["timeFrom"],
        "timeTo": payload.get("timeTo") or preset["timeTo"],
    }
    to_add = [category]
    item = payload.get("item")
    if isinstance(item, dict) and str(item.get("name") or "").strip():
        to_add.append(
            {
                "id": _uid(),
                "hotelId": prop.external_id,
                "kind": "item",
                "parentId": category_id,
                "name": str(item["name"]).strip(),
                "sortOrder": 0,
                "description": (item.get("description") or "").strip() or None,
                "price": float(item.get("price") or 0),
                "veg": bool(item.get("veg")),
                "available": item.get("available") is not False,
                "serviceSlot": None,
                "timeFrom": None,
                "timeTo": None,
            }
        )
    return replace_property_menu_rows(db, prop, rows + to_add)


def guest_visible_menu_rows(rows: list[dict[str, Any]], property_external_id: str) -> list[dict[str, Any]]:
    return [
        r
        for r in rows
        if r.get("hotelId") == property_external_id
        and (
            r.get("kind") in ("menu_category", "category")
            or (r.get("kind") == "item" and r.get("available") is not False)
        )
    ]


def resolve_property_for_menu(
    db: Session, organization_id: uuid.UUID, property_external_id: str
) -> Optional[HotelProperty]:
    return db.scalars(
        select(HotelProperty).where(
            HotelProperty.organization_id == organization_id,
            HotelProperty.external_id == property_external_id,
        ).limit(1)
    ).first()