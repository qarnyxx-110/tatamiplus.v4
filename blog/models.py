from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ObjectDoesNotExist
from django.db import models
from django.urls import NoReverseMatch, reverse
from django_jalali.db import models as jmodels


class BlogCategory(models.Model):
	"""Editable weblog taxonomy. Existing posts remain uncategorized by default."""

	objects = jmodels.jManager()

	name = models.CharField('نام دسته‌بندی', max_length=100)
	slug = models.SlugField('اسلاگ', max_length=100, unique=True, blank=True, allow_unicode=True)
	is_active = models.BooleanField('نمایش در سایت', default=True)
	sort_order = models.PositiveSmallIntegerField('ترتیب نمایش', default=0)
	created_at = jmodels.jDateTimeField('زمان ایجاد', auto_now_add=True)

	class Meta:
		verbose_name = 'دسته‌بندی وبلاگ'
		verbose_name_plural = 'دسته‌بندی‌های وبلاگ'
		ordering = ['sort_order', 'name']

	def __str__(self):
		return self.name


class BlogTag(models.Model):
	"""Optional tags for future public filtering; no current template depends on them."""

	objects = jmodels.jManager()

	name = models.CharField('نام برچسب', max_length=100)
	slug = models.SlugField('اسلاگ', max_length=100, unique=True, blank=True, allow_unicode=True)
	created_at = jmodels.jDateTimeField('زمان ایجاد', auto_now_add=True)

	class Meta:
		verbose_name = 'برچسب وبلاگ'
		verbose_name_plural = 'برچسب‌های وبلاگ'
		ordering = ['name']

	def __str__(self):
		return self.name


class Post(models.Model):
	"""A weblog entry.

	Written and published from Django Admin only — there is no public
	submission path. `is_published` is the single gate the public views
	check, and `published_at` is stamped the first time a post goes live.
	"""

	objects = jmodels.jManager()

	title = models.CharField('عنوان', max_length=200)
	slug = models.SlugField(
		'شناسهٔ نشانی',
		max_length=200,
		unique=True,
		blank=True,
		allow_unicode=True,
	)
	excerpt = models.TextField('خلاصه', blank=True)
	body = models.TextField('متن')
	cover = models.ImageField('تصویر شاخص', upload_to='blog/covers/%Y/%m/', blank=True)
	author = models.ForeignKey(
		settings.AUTH_USER_MODEL,
		verbose_name='نویسنده',
		on_delete=models.SET_NULL,
		null=True,
		blank=True,
		related_name='blog_posts',
	)
	is_published = models.BooleanField('منتشر شود', default=False)
	published_at = jmodels.jDateTimeField('زمان انتشار', null=True, blank=True)
	created_at = jmodels.jDateTimeField('زمان ایجاد', auto_now_add=True)
	updated_at = jmodels.jDateTimeField('آخرین ویرایش', auto_now=True)

	meta_description = models.CharField(
		'توضیح SEO', max_length=160, blank=True,
		help_text='خالی بگذارید تا از خلاصهٔ مقاله استفاده شود.',
	)
	meta_title = models.CharField(
		'عنوان SEO', max_length=70, blank=True,
		help_text='خالی بگذارید تا از عنوان مقاله استفاده شود.',
	)
	category = models.ForeignKey(
		BlogCategory, verbose_name='دسته‌بندی', on_delete=models.SET_NULL,
		null=True, blank=True, related_name='posts',
	)
	tags = models.ManyToManyField(
		BlogTag, verbose_name='برچسب‌ها', blank=True, related_name='posts',
	)

	class Meta:
		verbose_name = 'پست وبلاگ'
		verbose_name_plural = 'پست‌های وبلاگ'
		ordering = ['-published_at', '-created_at']

	def __str__(self):
		return self.title


# Public target registry intentionally excludes Quiz until its public URL and frontend are deployed.
LINKABLE = {
	('providers', 'provider'): {
		'url': 'providers:detail', 'arg': 'pk', 'label': 'خدمات تخصصی',
		'visible': {'is_active': True},
	},
	('gyms', 'gym'): {
		'url': 'gyms:detail', 'arg': 'pk', 'label': 'باشگاه ورزشی',
		'visible': {'status': 'active'},
	},
	('club', 'course'): {
		'url': 'club:course_detail', 'arg': 'slug', 'label': 'دورهٔ باشگاه مجازی',
		'visible': {'status': 'published'},
	},
}


class PostReference(models.Model):
	"""Optional link from an article to an existing public object."""

	object_id = models.PositiveIntegerField('شناسهٔ محتوا')
	content_type = models.ForeignKey(ContentType, verbose_name='نوع محتوا', on_delete=models.CASCADE)
	post = models.ForeignKey(Post, verbose_name='مقاله', on_delete=models.CASCADE, related_name='references')
	target = GenericForeignKey('content_type', 'object_id')

	class Meta:
		verbose_name = 'پیوند مرتبط'
		verbose_name_plural = 'پیوندهای مرتبط'
		ordering = ['pk']

	def __str__(self):
		return f'{self.post_id} → {self.content_type}:{self.object_id}'

	@property
	def config(self):
		return LINKABLE.get((self.content_type.app_label, self.content_type.model))

	def resolve(self):
		config = self.config
		if config is None:
			return None
		try:
			target = self.target
		except (ObjectDoesNotExist, ValueError):
			return None
		if target is None:
			return None
		for field, expected in config['visible'].items():
			if getattr(target, field, None) != expected:
				return None
		return target

	def get_absolute_url(self):
		target = self.resolve()
		if target is None or self.config is None:
			return None
		try:
			return reverse(self.config['url'], args=[getattr(target, self.config['arg'])])
		except NoReverseMatch:
			return None

