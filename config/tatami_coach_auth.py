import json
from time import time_ns

from django.contrib.auth import authenticate, get_user_model
from django.core import signing
from django.http import JsonResponse
from django.utils.crypto import constant_time_compare
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from decouple import config

from coaches.models import CoachPortfolio, CoachStudent


PROOF_SALT = 'tatami-training-coach'


def coach_allowed(user):
    return user is not None and user.is_active and user.role == 'coach'


def roster_for(user):
    captured_at = str(time_ns())
    links = CoachStudent.objects.filter(
        coach__user=user,
        coach__status__in=(CoachPortfolio.Status.APPROVED, CoachPortfolio.Status.PUBLISHED),
        student__is_active=True,
        student__role='student',
    ).select_related('student').order_by('student_id')
    return {
        'id': str(user.pk),
        'name': (user.get_full_name() or user.get_username())[:100],
        'capturedAt': captured_at,
        'students': [
            {'id': str(link.student_id), 'name': (link.student.get_full_name() or 'هنرجو')[:100]}
            for link in links
        ],
    }


@csrf_exempt
@require_POST
def coach_identity(request):
    # This route accepts only the training server's credentials and uses no browser session.
    secret = config('TATAMI_TRAINING_BRIDGE_KEY', default='')
    if len(secret) < 32 or not constant_time_compare(request.headers.get('Authorization', ''), f'Bearer {secret}'):
        return JsonResponse({}, status=403)
    if len(request.body) > 8192:
        return JsonResponse({}, status=413)
    try:
        payload = json.loads(request.body)
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({}, status=400)

    proof = payload.get('proof')
    if isinstance(proof, str):
        try:
            identity = signing.loads(proof, salt=PROOF_SALT, max_age=12 * 60 * 60)
        except signing.BadSignature:
            return JsonResponse({}, status=401)
        user = get_user_model().objects.filter(pk=identity['id']).first()
        if not coach_allowed(user) or not constant_time_compare(identity['auth'], user.get_session_auth_hash()):
            return JsonResponse({}, status=401)
        return JsonResponse({'valid': True, **roster_for(user)})

    username, password = payload.get('username'), payload.get('password')
    if not isinstance(username, str) or not 1 <= len(username) <= 150:
        return JsonResponse({}, status=401)
    if not isinstance(password, str) or not 1 <= len(password) <= 512:
        return JsonResponse({}, status=401)
    username = username.strip()
    model = get_user_model()
    if model.USERNAME_FIELD == 'phone':
        try:
            model.objects.get_by_natural_key(username)
        except model.DoesNotExist:
            # Some Tatami accounts have a username distinct from their phone sign-in.
            phone = model.objects.filter(username=username).values_list('phone', flat=True).first()
            username = phone or username
    user = authenticate(request, username=username, password=password)
    if not coach_allowed(user):
        return JsonResponse({}, status=401)
    proof = signing.dumps({'id': str(user.pk), 'auth': user.get_session_auth_hash()}, salt=PROOF_SALT)
    return JsonResponse({**roster_for(user), 'proof': proof})
