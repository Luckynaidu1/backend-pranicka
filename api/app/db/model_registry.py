"""SQLAlchemy model import registry (Hospixo pattern)."""


def import_all_models() -> None:
    import app.db.models.admin  # noqa: F401
    import app.db.models.hotel  # noqa: F401
    import app.db.models.identity  # noqa: F401