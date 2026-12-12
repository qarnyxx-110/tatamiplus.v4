import io
import secrets
import warnings

from django import forms
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError


MAX_RECEIPT_BYTES = 8 * 1024 * 1024
MAX_RECEIPT_PIXELS = 18_000_000
MAX_RECEIPT_DIMENSION = 8_000
ALLOWED_RECEIPT_FORMATS = {'JPEG', 'PNG', 'WEBP'}


class TransferReceiptForm(forms.Form):
    receipt = forms.ImageField(
        label='تصویر رسید پرداخت',
        widget=forms.ClearableFileInput(attrs={'accept': 'image/jpeg,image/png,image/webp'}),
    )
    payer_name = forms.CharField(label='نام واریزکننده', max_length=150, required=False)
    tracking_code = forms.CharField(label='کد پیگیری بانکی', max_length=80, required=False)

    def clean_receipt(self):
        uploaded = self.cleaned_data['receipt']
        if uploaded.size > MAX_RECEIPT_BYTES:
            raise forms.ValidationError('حجم تصویر رسید نباید بیشتر از ۸ مگابایت باشد.')

        try:
            with warnings.catch_warnings():
                warnings.simplefilter('error', Image.DecompressionBombWarning)
                uploaded.seek(0)
                image = Image.open(uploaded)
                if image.format not in ALLOWED_RECEIPT_FORMATS:
                    raise forms.ValidationError('فقط تصویر JPEG، PNG یا WebP پذیرفته می‌شود.')
                if getattr(image, 'is_animated', False) or getattr(image, 'n_frames', 1) != 1:
                    raise forms.ValidationError('تصویر متحرک پذیرفته نمی‌شود.')
                width, height = image.size
                if (
                    width < 1
                    or height < 1
                    or width > MAX_RECEIPT_DIMENSION
                    or height > MAX_RECEIPT_DIMENSION
                    or width * height > MAX_RECEIPT_PIXELS
                ):
                    raise forms.ValidationError('ابعاد تصویر رسید بیش از حد مجاز است.')
                image.verify()

                uploaded.seek(0)
                image = Image.open(uploaded)
                image.load()
                image = ImageOps.exif_transpose(image)
                if image.mode in ('RGBA', 'LA', 'P'):
                    rgba = image.convert('RGBA')
                    background = Image.new('RGB', rgba.size, 'white')
                    background.paste(rgba, mask=rgba.getchannel('A'))
                    image = background
                else:
                    image = image.convert('RGB')

                output = io.BytesIO()
                image.save(output, format='JPEG', quality=85, optimize=True)
                sanitized = output.getvalue()
                if len(sanitized) > MAX_RECEIPT_BYTES:
                    raise forms.ValidationError('حجم تصویر پردازش‌شده بیش از ۸ مگابایت است؛ تصویر را با وضوح یا حجم کمتر ارسال کنید.')
                return ContentFile(sanitized, name=f'{secrets.token_hex(32)}.jpg')
        except forms.ValidationError:
            raise
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
            raise forms.ValidationError('فایل ارسالی تصویر معتبر و قابل‌خواندن نیست.') from exc
        finally:
            uploaded.seek(0)
