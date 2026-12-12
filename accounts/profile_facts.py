"""Small, role-specific profile facts contributed by their owning apps."""

_registry = {}


def register(role, fn):
    _registry.setdefault(role, []).append(fn)


def facts(user):
    rows = []
    for fn in _registry.get(user.role, ()):
        rows.extend(fn(user) or [])
    return rows
