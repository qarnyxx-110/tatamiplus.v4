import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import services
from .models import Quiz, QuizAttempt, QuizCategory
from .signals import attempt_completed

FINISHED = (QuizAttempt.Status.COMPLETED, QuizAttempt.Status.EXPIRED)
logger = logging.getLogger(__name__)


def quiz_list(request):
    """List published quizzes and optionally filter by an active category."""
    quizzes = Quiz.objects.filter(status=Quiz.Status.PUBLISHED).select_related('category')
    categories = (
        QuizCategory.objects
        .filter(is_active=True, quizzes__status=Quiz.Status.PUBLISHED)
        .distinct()
    )
    active_category = request.GET.get('category', '').strip()
    if active_category:
        quizzes = quizzes.filter(category__slug=active_category, category__is_active=True)
    page = Paginator(quizzes, 12).get_page(request.GET.get('page'))
    return render(request, 'quiz/list.html', {
        'page': page,
        'categories': categories,
        'active_category': active_category,
    })


def quiz_detail(request, slug):
    quiz = get_object_or_404(Quiz, slug=slug, status=Quiz.Status.PUBLISHED)
    attempt = _active_attempt(request.user, quiz) if request.user.is_authenticated else None
    context = {
        'quiz': quiz,
        'attempt': attempt,
        'presented_count': len(services.presented(attempt)) if attempt else services.presented_count(quiz),
        'pass_score': attempt.pass_score_snapshot if attempt else quiz.pass_score,
        'time_limit_minutes': attempt.time_limit_minutes_snapshot if attempt else quiz.time_limit_minutes,
        'show_correct_answers': attempt.show_correct_answers_snapshot if attempt else quiz.show_correct_answers,
    }
    return render(request, 'quiz/detail.html', context)


@login_required
@require_POST
def quiz_start(request, slug):
    """Create exactly one active attempt and freeze the quiz rules into it."""
    quiz = get_object_or_404(Quiz, slug=slug, status=Quiz.Status.PUBLISHED)
    attempt = _active_attempt(request.user, quiz)
    if attempt is not None:
        return _resume_or_void(request, quiz, attempt)

    question_ids = services.sample_question_ids(quiz)
    if not question_ids:
        messages.error(request, 'این آزمون فعلاً سؤال قابل اجرایی ندارد.')
        return redirect('quiz:detail', slug=quiz.slug)

    try:
        with transaction.atomic():
            attempt = QuizAttempt.objects.create(
                user=request.user,
                quiz=quiz,
                question_ids=question_ids,
                pass_score_snapshot=quiz.pass_score,
                time_limit_minutes_snapshot=quiz.time_limit_minutes or 0,
                show_correct_answers_snapshot=quiz.show_correct_answers,
            )
    except IntegrityError:
        # A concurrent start request may have won the unique active-attempt constraint.
        attempt = _active_attempt(request.user, quiz)
        if attempt is None:
            raise
    return redirect('quiz:take', slug=quiz.slug)


@login_required
def quiz_take(request, slug):
    quiz = get_object_or_404(Quiz, slug=slug)
    attempt = _active_attempt(request.user, quiz)
    if attempt is None:
        if quiz.status != Quiz.Status.PUBLISHED:
            from django.http import Http404
            raise Http404('Published quiz not found.')
        return _nudge(request, quiz)

    if services.is_overdue(attempt):
        _expire_attempt_once(attempt)
        if attempt.status == QuizAttempt.Status.EXPIRED:
            messages.warning(request, 'مهلت این آزمون تمام شد و پاسخ‌ها ثبت نشدند.')
        return redirect('quiz:result', pk=attempt.pk)

    questions = services.presented(attempt)
    if not questions:
        _expire_attempt_once(attempt)
        if attempt.status == QuizAttempt.Status.EXPIRED:
            messages.error(request, 'سؤال‌های این آزمون در دسترس نیستند؛ نتیجه با نمرهٔ صفر ثبت شد.')
        return redirect('quiz:result', pk=attempt.pk)

    return render(request, 'quiz/take.html', {
        'quiz': quiz,
        'attempt': attempt,
        'questions': questions,
        'deadline': services.deadline_of(attempt),
    })


@login_required
@require_POST
def quiz_submit(request, slug):
    """Grade exactly once using a conditional state transition, including on SQLite."""
    quiz = get_object_or_404(Quiz, slug=slug)
    attempt = _active_attempt(request.user, quiz)
    if attempt is None:
        if quiz.status != Quiz.Status.PUBLISHED:
            from django.http import Http404
            raise Http404('Published quiz not found.')
        return _nudge(request, quiz)

    if services.is_overdue(attempt):
        _expire_attempt_once(attempt)
        if attempt.status == QuizAttempt.Status.EXPIRED:
            messages.warning(request, 'مهلت این آزمون تمام شد و پاسخ‌ها ثبت نشدند.')
        return redirect('quiz:result', pk=attempt.pk)

    services.grade(attempt, services.collect_answers(request.POST))
    completed_at = timezone.now()
    updated = QuizAttempt.objects.filter(
        pk=attempt.pk,
        user=request.user,
        status=QuizAttempt.Status.IN_PROGRESS,
    ).update(
        status=QuizAttempt.Status.COMPLETED,
        completed_at=completed_at,
        answers=attempt.answers,
        correct_count=attempt.correct_count,
        total=attempt.total,
        score=attempt.score,
    )
    if not updated:
        # A concurrent submission or expiry already won the state transition.
        # Never grade again and never emit a second completion signal.
        finished = get_object_or_404(
            QuizAttempt,
            pk=attempt.pk,
            user=request.user,
            status__in=FINISHED,
        )
        messages.info(request, 'نتیجهٔ این تلاش قبلاً ثبت شده است.')
        return redirect('quiz:result', pk=finished.pk)

    attempt_id = attempt.pk
    # Dispatch only after the atomic UPDATE. A retry cannot win the same
    # IN_PROGRESS -> COMPLETED transition and therefore cannot emit again.
    fresh_attempt = QuizAttempt.objects.select_related('quiz', 'user').get(pk=attempt_id)
    for receiver, response in attempt_completed.send_robust(
        sender=QuizAttempt,
        user=fresh_attempt.user,
        quiz=fresh_attempt.quiz,
        attempt=fresh_attempt,
    ):
        if isinstance(response, Exception):
            logger.error(
                'Quiz reward receiver %r failed for attempt %s',
                receiver,
                attempt_id,
                exc_info=(type(response), response, response.__traceback__),
            )

    messages.success(request, 'نتیجهٔ آزمون شما ثبت شد.')
    return redirect('quiz:result', pk=attempt_id)


@login_required
def attempt_result(request, pk):
    attempt = get_object_or_404(
        QuizAttempt,
        pk=pk,
        user=request.user,
        status__in=FINISHED,
    )
    quiz = attempt.quiz
    review = []
    if attempt.show_correct_answers_snapshot and attempt.status == QuizAttempt.Status.COMPLETED:
        chosen = {int(key): value for key, value in attempt.answers.items()}
        for question in services.presented(attempt):
            review.append({
                'question': question,
                'choices': list(question.choices.all()),
                'picked': chosen.get(question.pk),
            })
    return render(request, 'quiz/result.html', {
        'attempt': attempt,
        'quiz': quiz,
        'review': review,
        'pass_score': attempt.pass_score_snapshot,
        'show_correct_answers': attempt.show_correct_answers_snapshot,
    })


@login_required
def attempt_history(request):
    attempts = (
        request.user.quiz_attempts
        .filter(status__in=FINISHED)
        .select_related('quiz')
    )
    page = Paginator(attempts, 20).get_page(request.GET.get('page'))
    return render(request, 'quiz/history.html', {'page': page})


def _active_attempt(user, quiz):
    return QuizAttempt.objects.filter(
        user=user,
        quiz=quiz,
        status=QuizAttempt.Status.IN_PROGRESS,
    ).first()


def _expire_attempt_once(attempt):
    """Expire only an active attempt; never overwrite a result won by a race."""
    updated = QuizAttempt.objects.filter(
        pk=attempt.pk,
        status=QuizAttempt.Status.IN_PROGRESS,
    ).update(
        status=QuizAttempt.Status.EXPIRED,
        completed_at=timezone.now(),
        answers={},
        correct_count=0,
        total=len(attempt.question_ids),
        score=0,
    )
    attempt.refresh_from_db()
    return bool(updated)


def _resume_or_void(request, quiz, attempt):
    if services.is_overdue(attempt):
        _expire_attempt_once(attempt)
        if attempt.status == QuizAttempt.Status.EXPIRED:
            messages.warning(request, 'مهلت این آزمون تمام شده بود؛ نتیجه با نمرهٔ صفر ثبت شد.')
        return redirect('quiz:result', pk=attempt.pk)
    messages.info(request, 'آزمون نیمه‌کارهٔ شما ادامه دارد.')
    return redirect('quiz:take', slug=quiz.slug)


def _nudge(request, quiz):
    finished = (
        QuizAttempt.objects
        .filter(user=request.user, quiz=quiz, status__in=FINISHED)
        .order_by('-created_at')
        .first()
    )
    if finished is not None:
        messages.info(request, 'این آزمون را قبلاً تمام کرده‌اید؛ نتیجهٔ آخرین تلاش را می‌بینید.')
        return redirect('quiz:result', pk=finished.pk)
    messages.info(request, 'برای شروع، ابتدا دکمهٔ شروع آزمون را بزنید.')
    return redirect('quiz:detail', slug=quiz.slug)
