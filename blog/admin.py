from django.contrib import admin
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.utils import timezone
from django.utils.text import slugify
from django_jalali.admin.filters import JDateFieldListFilter

from .models import LINKABLE, BlogCategory, BlogTag, Post, PostReference


def unique_slug(model, instance, source, fallback='post'):
	base = slugify(source, allow_unicode=True) or fallback
	slug = base
	suffix = 2
	while model.objects.filter(slug=slug).exclude(pk=instance.pk).exists():
		slug = f'{base}-{suffix}'
		suffix += 1
	return slug


@admin.register(BlogCategory)
class BlogCategoryAdmin(admin.ModelAdmin):
	list_display = ('name', 'slug', 'is_active', 'sort_order')
	list_editable = ('is_active', 'sort_order')
	search_fields = ('name', 'slug')
	fields = ('name', 'slug', 'is_active', 'sort_order')

	def save_model(self, request, obj, form, change):
		if not obj.slug:
			obj.slug = unique_slug(BlogCategory, obj, obj.name, fallback='category')
		super().save_model(request, obj, form, change)


@admin.register(BlogTag)
class BlogTagAdmin(admin.ModelAdmin):
	list_display = ('name', 'slug')
	search_fields = ('name',)
	fields = ('name', 'slug')

	def save_model(self, request, obj, form, change):
		if not obj.slug:
			obj.slug = unique_slug(BlogTag, obj, obj.name, fallback='tag')
		super().save_model(request, obj, form, change)


class PostReferenceInline(admin.TabularInline):
	model = PostReference
	extra = 1
	fields = ('content_type', 'object_id')

	def formfield_for_foreignkey(self, db_field, request, **kwargs):
		if db_field.name == 'content_type':
			conditions = Q()
			for app_label, model_name in LINKABLE:
				conditions |= Q(app_label=app_label, model=model_name)
			kwargs['queryset'] = ContentType.objects.filter(conditions).order_by('app_label', 'model')
		return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
	list_display = ('title', 'author', 'is_published', 'published_at', 'updated_at')
	list_filter = ('is_published', ('published_at', JDateFieldListFilter))
	search_fields = ('title', 'excerpt', 'body')
	fields = (
		'title',
		'slug',
		'category',
		'tags',
		'meta_title',
		'meta_description',
		'excerpt',
		'body',
		'cover',
		'author',
		'is_published',
		'published_at',
		'created_at',
		'updated_at',
	)
	readonly_fields = ('created_at', 'updated_at')
	filter_horizontal = ('tags',)
	inlines = [PostReferenceInline]

	def save_model(self, request, obj, form, change):
		if not obj.slug:
			obj.slug = self._unique_slug(obj)
		if obj.is_published and not obj.published_at:
			# The first publish stamps the date; later edits keep it.
			obj.published_at = timezone.now()
		if not obj.author_id:
			obj.author = request.user
		super().save_model(request, obj, form, change)

	@staticmethod
	def _unique_slug(post):
		base = slugify(post.title, allow_unicode=True) or 'post'
		slug = base
		suffix = 2
		while Post.objects.filter(slug=slug).exclude(pk=post.pk).exists():
			slug = f'{base}-{suffix}'
			suffix += 1
		return slug
