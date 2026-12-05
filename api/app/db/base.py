"""Single SQLAlchemy declarative base for the whole platform."""
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass