"""Re-export single declarative base (canonical: `app.db.base`)."""
from app.db.base import Base

__all__ = ["Base"]