from django.contrib import admin
from django.core.exceptions import ValidationError
from django.forms.models import BaseInlineFormSet
from django.utils.text import slugify

from .models import Choice, Question, Quiz, QuizAttempt, QuizCategory


@admin.register(QuizCategory)
class QuizCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'is_active', 'sort_order')
    list_editable = ('is_active', 'sort_order')
    search_fields = ('name', 'slug')


class QuestionInline(admin.TabularInline):
    model = Question
    extra = 1
    fields = ('order', 'text', 'explanation')


class ChoiceInlineFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(form.errors for form in self.forms):
            return
        live = [
            form.cleaned_data for form in self.forms
            if getattr(form, 'cleaned_data', None)
            and form.cleaned_data.get('text')
            and not form.cleaned_data.get('DELETE')
        ]
        if len(live) < 2:
            raise ValidationError('هر سوال باید دست‌کم دو گزینه داشته باشد.')
        if not any(data.get('is_correct') for data in live):
            raise ValidationError('دست‌کم یک گزینه باید به‌عنوان پاسخ درست علامت بخورد.')


class ChoiceInline(admin.TabularInline):
    model = Choice
    extra = 2
    min_num = 2
    validate_min = True
    fields = ('order', 'text', 'is_correct')
    formset = ChoiceInlineFormSet


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ('text', 'quiz', 'order')
    list_filter = ('quiz',)
    search_fields = ('text', 'quiz__title')
    fields = ('quiz', 'order', 'text', 'explanation')
    inlines = (ChoiceInline,)


@admin.register(Quiz)
class QuizAdmin(admin.ModelAdmin):
    list_display = (
        'title', 'category', 'status', 'pass_score', 'time_limit_minutes',
        'show_correct_answers', 'created_at',
    )
    list_filter = ('status', 'category', 'show_correct_answers')
    search_fields = ('title', 'slug', 'description')
    fields = (
        'title', 'slug', 'description', 'category', 'question_count',
        'time_limit_minutes', 'pass_score', 'show_correct_answers',
        'status', 'created_at', 'updated_at',
    )
    readonly_fields = ('created_at', 'updated_at')
    inlines = (QuestionInline,)

    def save_model(self, request, obj, form, change):
        if not obj.slug:
            obj.slug = self._unique_slug(obj)
        super().save_model(request, obj, form, change)

    @staticmethod
    def _unique_slug(quiz):
        base = slugify(quiz.title, allow_unicode=True) or 'quiz'
        slug = base
        suffix = 2
        while Quiz.objects.filter(slug=slug).exclude(pk=quiz.pk).exists():
            slug = f'{base}-{suffix}'
            suffix += 1
        return slug


@admin.register(QuizAttempt)
class QuizAttemptAdmin(admin.ModelAdmin):
    list_display = (
        'user', 'quiz', 'status', 'correct_count', 'total', 'score',
        'pass_score_snapshot', 'created_at', 'completed_at',
    )
    list_filter = ('status', 'quiz')
    search_fields = ('user__phone', 'quiz__title')
    readonly_fields = (
        'quiz', 'user', 'status', 'question_ids', 'answers',
        'correct_count', 'total', 'score', 'created_at', 'completed_at',
        'pass_score_snapshot', 'time_limit_minutes_snapshot',
        'show_correct_answers_snapshot',
    )

    def has_add_permission(self, request):
        return False
