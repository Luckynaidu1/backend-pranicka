import enum


class AccountScopeType(str, enum.Enum):
    company = "company"
    branch = "branch"


class AccountProductType(str, enum.Enum):
    hotel = "hotel"
    pg = "pg"


class InvitationStatus(str, enum.Enum):
    pending = "pending"
    accepted = "accepted"
    expired = "expired"
    revoked = "revoked"


class InvitationRole(str, enum.Enum):
    org_admin = "org_admin"
    operator = "operator"
    viewer = "viewer"