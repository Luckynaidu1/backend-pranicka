class HotelConflictError(Exception):
    pass


class HotelNotFoundError(Exception):
    pass


class HotelValidationError(Exception):
    pass


def map_hotel_error(exc: Exception) -> tuple[int, str]:
    if isinstance(exc, HotelConflictError):
        return 409, str(exc)
    if isinstance(exc, HotelNotFoundError):
        return 404, str(exc)
    if isinstance(exc, HotelValidationError):
        return 400, str(exc)
    if "cannot be deleted" in str(exc).lower():
        return 409, str(exc)
    if "Unknown room category" in str(exc):
        return 400, str(exc)
    return 400, str(exc)