import random
from datetime import timedelta

from django.utils import timezone

from .models import QuizAttempt


def servable_questions(quiz):
    questions = list(quiz.questions.prefetch_related('choices').order_by('order', 'id'))
    return [question for question in questions if _is_servable(question)]


def _is_servable(question):
    choices = list(question.choices.all())
    return len(choices) >= 2 and any(choice.is_correct for choice in choices)


def presented_count(quiz):
    total = len(servable_questions(quiz))
    if quiz.question_count and quiz.question_count < total:
        return quiz.question_count
    return total


def sample_question_ids(quiz):
    questions = servable_questions(quiz)
    if quiz.question_count and quiz.question_count < len(questions):
        questions = random.sample(questions, quiz.question_count)
    return [question.pk for question in questions]


def presented(attempt):
    usable = {question.pk: question for question in servable_questions(attempt.quiz)}
    return [usable[pid] for pid in attempt.question_ids if pid in usable]


def collect_answers(post):
    submitted = {}
    for key in post:
        if not key.startswith('answer_'):
            continue
        try:
            submitted[int(key[len('answer_'):])] = int(post[key])
        except (TypeError, ValueError):
            continue
    return submitted


def grade(attempt, submitted):
    questions = presented(attempt)
    answers = {}
    correct = 0
    for question in questions:
        choice = _choice_for(question, submitted.get(question.pk))
        if choice is None:
            continue
        answers[str(question.pk)] = choice.pk
        if choice.is_correct:
            correct += 1
    total = len(questions)
    attempt.answers = answers
    attempt.correct_count = correct
    attempt.total = total
    attempt.score = int(correct * 100 / total + 0.5) if total else 0
    return attempt


def _choice_for(question, choice_id):
    if choice_id is None:
        return None
    for choice in question.choices.all():
        if choice.pk == choice_id:
            return choice
    return None


def deadline_of(attempt, quiz=None):
    """The deadline frozen when the attempt was started.

    The optional quiz argument is retained for compatibility with the first
    version; current quiz settings must not rewrite a live attempt's deadline.
    """
    minutes = attempt.time_limit_minutes_snapshot
    if not minutes:
        return None
    return attempt.created_at + timedelta(minutes=minutes)


def is_overdue(attempt, quiz=None):
    deadline = deadline_of(attempt, quiz)
    return deadline is not None and timezone.now() > deadline


def void(attempt):
    attempt.status = QuizAttempt.Status.EXPIRED
    attempt.completed_at = timezone.now()
    attempt.answers = {}
    attempt.correct_count = 0
    attempt.total = len(attempt.question_ids)
    attempt.score = 0
    attempt.save(update_fields=['status', 'completed_at', 'answers', 'correct_count', 'total', 'score'])
    return attempt
