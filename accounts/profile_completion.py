"""Role-aware profile completion registry; deliberately has no HTML dependency."""

from .models import User

_COMMON_LABEL = 'اطلاعات پایه'
_registry = {}


def section(label):
    def decorator(fn):
        fn.section_label = label
        return fn
    return decorator


def register(role, fn):
    _registry[role] = fn


def _common(user):
    # The current deployment has no public User.image field. Do not count
    # an avatar until public media serving is explicitly configured.
    items = (bool((user.first_name or '').strip()), bool((user.city or '').strip()))
    return sum(items), len(items)


@section('اطلاعات هنرجو')
def _student(user):
    profile = getattr(user, 'student_profile', None)
    if profile is None:
        return 0, 3
    items = tuple(bool((value or '').strip()) for value in (profile.discipline, profile.level, profile.belt))
    return sum(items), len(items)


def _student_missing(user):
    profile = getattr(user, 'student_profile', None)
    labels = []
    for name, label in (('discipline', 'رشته'), ('level', 'سطح'), ('belt', 'کمربند')):
        value = getattr(profile, name, None) if profile is not None else None
        if isinstance(value, str):
            value = value.strip()
        if not value:
            labels.append(label)
    return labels


_student.missing = _student_missing
register(User.Role.STUDENT, _student)


def _rows(user):
    rows = [(_COMMON_LABEL, *_common(user))]
    fn = _registry.get(user.role)
    if fn is not None:
        label = getattr(fn, 'section_label', None)
        label = label or dict(User.Role.choices).get(user.role, 'اطلاعات ویژه')
        rows.append((label, *fn(user)))
    return rows


def percent(user):
    rows = _rows(user)
    total = sum(row_total for _, _, row_total in rows)
    if not total:
        return 0
    earned = sum(row_earned for _, row_earned, _ in rows)
    return int(earned * 100 / total)


def breakdown(user):
    return _rows(user)


def missing(user):
    labels = []
    if not (user.first_name or '').strip():
        labels.append('نام')
    if not (user.city or '').strip():
        labels.append('شهر')
    fn = _registry.get(user.role)
    companion = getattr(fn, 'missing', None)
    if companion is not None:
        labels.extend(companion(user))
    return labels
