def test_canonical_orm_imports():
    from app.db.models.admin import Account
    from app.db.models.hotel import HotelProperty
    from app.db.models.identity import Organization, PlatformUser

    assert Account.__tablename__ == "accounts"
    assert HotelProperty.__tablename__ == "hotel_properties"
    assert Organization.__tablename__ == "organizations"
    assert PlatformUser.__tablename__ == "users"


def test_no_duplicate_hotel_base():
    from app.db.base import Base
    from app.db.models.hotel import HotelProperty

    assert HotelProperty.__mro__[1] is Base