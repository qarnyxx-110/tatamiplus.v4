from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import JSONField
from django_jalali.db import models as jmodels


class QuizCategory(models.Model):
    """One row per quiz group; its taxonomy is editable in Django Admin."""

    objects = jmodels.jManager()

    name = models.CharField('نام دسته‌بندی', max_length=100)
    slug = models.SlugField('اسلاگ', max_length=100, unique=True, allow_unicode=True)
    is_active = models.BooleanField('نمایش در سایت', default=True)
    sort_order = models.PositiveSmallIntegerField('ترتیب نمایش', default=0)
    created_at = jmodels.jDateTimeField('زمان ایجاد', auto_now_add=True)

    class Meta:
        verbose_name = 'دسته‌بندی آزمون'
        verbose_name_plural = 'دسته‌بندی‌های آزمون'
        ordering = ['sort_order', 'name']

    def clean(self):
        super().clean()
        self.slug = (self.slug or '').strip()
        if not self.slug:
            raise ValidationError({'slug': 'اسلاگ نمی‌تواند خالی باشد.'})

    def __str__(self):
        return self.name


class Quiz(models.Model):
    """A short interactive quiz published by the team and taken by users."""

    objects = jmodels.jManager()

    class Status(models.TextChoices):
        DRAFT = 'draft', 'پیش‌نویس'
        PUBLISHED = 'published', 'منتشرشده'

    title = models.CharField('عنوان', max_length=180)
    slug = models.SlugField('شناسهٔ نشانی', max_length=200, unique=True, blank=True, allow_unicode=True)
    description = models.TextField('توضیح کوتاه', blank=True)
    category = models.ForeignKey(
        QuizCategory, verbose_name='دسته‌بندی', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='quizzes',
    )
    question_count = models.PositiveSmallIntegerField(
        'تعداد سوال', default=0,
        help_text='۰ یعنی همهٔ سوال‌های قابل اجرای این آزمون.',
    )
    time_limit_minutes = models.PositiveSmallIntegerField(
        'مدت آزمون (دقیقه)', null=True, blank=True,
        validators=[MinValueValidator(1)],
        help_text='خالی یعنی بدون محدودیت زمانی.',
    )
    pass_score = models.PositiveSmallIntegerField(
        'نمرهٔ قبولی (درصد)', default=60,
        validators=[MinValueValidator(1), MaxValueValidator(100)],
    )
    show_correct_answers = models.BooleanField('نمایش پاسخ درست و توضیح پس از آزمون', default=True)
    status = models.CharField('وضعیت', max_length=20, choices=Status.choices, default=Status.DRAFT)
    created_at = jmodels.jDateTimeField('زمان ایجاد', auto_now_add=True)
    updated_at = jmodels.jDateTimeField('آخرین ویرایش', auto_now=True)

    class Meta:
        verbose_name = 'آزمون'
        verbose_name_plural = 'آزمون‌ها'
        ordering = ['-created_at']

    def __str__(self):
        return self.title


class Question(models.Model):
    objects = jmodels.jManager()

    quiz = models.ForeignKey(Quiz, verbose_name='آزمون', on_delete=models.CASCADE, related_name='questions')
    text = models.TextField('متن سوال')
    explanation = models.TextField('توضیح پاسخ', blank=True)
    order = models.PositiveSmallIntegerField('ترتیب نمایش', default=0)

    class Meta:
        verbose_name = 'سوال'
        verbose_name_plural = 'سوال‌ها'
        ordering = ['order', 'id']

    def __str__(self):
        return self.text[:60]


class Choice(models.Model):
    objects = jmodels.jManager()

    question = models.ForeignKey(Question, verbose_name='سوال', on_delete=models.CASCADE, related_name='choices')
    text = models.TextField('متن گزینه')
    is_correct = models.BooleanField('پاسخ درست', default=False)
    order = models.PositiveSmallIntegerField('ترتیب نمایش', default=0)

    class Meta:
        verbose_name = 'گزینه'
        verbose_name_plural = 'گزینه‌ها'
        ordering = ['order', 'id']

    def __str__(self):
        return self.text[:60]


class QuizAttempt(models.Model):
    """One signed-in user's immutable run through one quiz."""

    objects = jmodels.jManager()

    class Status(models.TextChoices):
        IN_PROGRESS = 'in_progress', 'در حال انجام'
        COMPLETED = 'completed', 'تمام‌شده'
        EXPIRED = 'expired', 'مهلت تمام شده'

    quiz = models.ForeignKey(Quiz, verbose_name='آزمون', on_delete=models.CASCADE, related_name='attempts')
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name='کاربر', on_delete=models.CASCADE,
        related_name='quiz_attempts',
    )
    status = models.CharField('وضعیت', max_length=20, choices=Status.choices, default=Status.IN_PROGRESS)
    question_ids = JSONField('سوال‌های این آزمون', default=list)
    answers = JSONField('پاسخ‌های ثبت‌شده', default=dict)
    correct_count = models.PositiveSmallIntegerField('پاسخ درست', default=0)
    total = models.PositiveSmallIntegerField('تعداد سوال نمره‌گرفته‌شده', default=0)
    score = models.PositiveSmallIntegerField('نمره (درصد)', default=0)
    created_at = models.DateTimeField('شروع', auto_now_add=True)
    completed_at = models.DateTimeField('پایان', null=True, blank=True)
    gems_earned = models.PositiveIntegerField('جم دریافتی', default=0)
    # Freeze the rules visible when this attempt began. Later admin edits
    # must not rewrite old pass/fail results or deadlines.
    pass_score_snapshot = models.PositiveSmallIntegerField(
        'حدنصاب قبولی در زمان شروع', default=60,
        validators=[MinValueValidator(1), MaxValueValidator(100)],
    )
    time_limit_minutes_snapshot = models.PositiveSmallIntegerField(
        'مدت آزمون در زمان شروع', default=0,
        help_text='۰ یعنی بدون محدودیت زمانی.',
    )
    show_correct_answers_snapshot = models.BooleanField(
        'نمایش پاسخ‌ها در زمان شروع', default=True,
    )

    class Meta:
        verbose_name = 'نتیجهٔ آزمون'
        verbose_name_plural = 'نتایج آزمون'
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'quiz'], condition=models.Q(status='in_progress'),
                name='unique_active_quiz_attempt',
            ),
        ]

    @property
    def passed(self):
        return self.status == self.Status.COMPLETED and self.score >= self.pass_score_snapshot

    def __str__(self):
        return f'{self.user} — {self.quiz} — {self.score}%'
