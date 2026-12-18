"""What each tenant role may do. Later sprints add permissions as features arrive."""

PERMISSIONS = frozenset(
    {
        "tenant.read",
        "tenant.update",
        "settings.read",
        "settings.manage",
        "members.read",
        "members.manage",
        "audit.read",
        "whatsapp.read",
        "whatsapp.send",
        "whatsapp.manage",
    }
)

_READ = frozenset({"tenant.read", "settings.read"})

ROLES: dict[str, frozenset[str]] = {
    "owner": PERMISSIONS,
    "admin": PERMISSIONS,
    "manager": _READ | {"members.read", "whatsapp.read", "whatsapp.send"},
    "agent": _READ | {"whatsapp.send"},
    "viewer": _READ,
}


def permissions_for(role: str) -> frozenset[str]:
    return ROLES.get(role, frozenset())
