import os
import secrets
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, SuspiciousFileOperation
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible
from django.utils import timezone


@deconstructible
class PaymentReceiptStorage(FileSystemStorage):
    """Store sanitized receipt images outside public media and never expose URLs."""

    def __init__(self):
        configured_root = getattr(settings, 'PRIVATE_UPLOAD_ROOT', None)
        if not configured_root:
            raise ImproperlyConfigured('PRIVATE_UPLOAD_ROOT must be configured for payment receipts.')

        configured_path = Path(configured_root).expanduser()
        if configured_path.is_symlink():
            raise ImproperlyConfigured('PRIVATE_UPLOAD_ROOT must not be a symbolic link.')
        absolute_configured = configured_path.absolute()
        current = Path(absolute_configured.anchor)
        for part in absolute_configured.parts[1:]:
            current = current / part
            if current.is_symlink():
                raise ImproperlyConfigured('PRIVATE_UPLOAD_ROOT path cannot contain symbolic links.')
        private_root = configured_path.resolve()
        receipt_root = private_root / 'payment_receipts'
        if receipt_root.is_symlink() or (receipt_root.exists() and not receipt_root.is_dir()):
            raise ImproperlyConfigured('Payment receipt storage path must be a real directory, not a symlink or file.')
        for public_setting in ('MEDIA_ROOT', 'STATIC_ROOT'):
            public_value = getattr(settings, public_setting, None)
            if not public_value:
                continue
            public_root = Path(public_value).expanduser().resolve()
            if (
                receipt_root == public_root
                or public_root in receipt_root.parents
                or receipt_root in public_root.parents
            ):
                raise ImproperlyConfigured('Payment receipt storage must not overlap public media/static directories.')

        super().__init__(
            location=str(receipt_root),
            base_url=None,
            file_permissions_mode=0o600,
            directory_permissions_mode=0o700,
        )
        self.private_root = private_root
        self.receipt_root = receipt_root

    def _safe_path(self, name, *, must_exist=False):
        path = Path(self.path(name))
        current_root = Path(self.private_root.anchor)
        for part in self.private_root.parts[1:]:
            current_root = current_root / part
            if current_root.is_symlink():
                raise SuspiciousFileOperation('Private upload root cannot contain symbolic links.')
        if self.receipt_root.is_symlink():
            raise SuspiciousFileOperation('Payment receipt directory cannot be a symbolic link.')
        current = self.receipt_root
        try:
            relative = path.relative_to(self.receipt_root)
        except ValueError as exc:
            raise SuspiciousFileOperation('Payment receipt path escaped its private directory.') from exc
        for part in relative.parts:
            current = current / part
            if current.is_symlink():
                raise SuspiciousFileOperation('Payment receipt paths cannot contain symbolic links.')
        try:
            resolved = path.resolve(strict=must_exist)
            resolved.relative_to(self.receipt_root.resolve(strict=True))
        except (OSError, ValueError) as exc:
            raise SuspiciousFileOperation('Payment receipt path is not inside private storage.') from exc
        return path

    def _save(self, name, content):
        if self.receipt_root.is_symlink():
            raise SuspiciousFileOperation('Payment receipt directory cannot be a symbolic link.')
        self.receipt_root.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(self.receipt_root, 0o700)

        relative = Path(name)
        if relative.is_absolute() or '..' in relative.parts:
            raise SuspiciousFileOperation('Invalid payment receipt path.')
        parent = self.receipt_root
        for part in relative.parts[:-1]:
            parent = parent / part
            if parent.exists() and (parent.is_symlink() or not parent.is_dir()):
                raise SuspiciousFileOperation('Payment receipt directory is unsafe.')
            parent.mkdir(mode=0o700, exist_ok=True)
            os.chmod(parent, 0o700)

        self._safe_path(name)
        saved_name = super()._save(name, content)
        saved_path = self._safe_path(saved_name, must_exist=True)
        os.chmod(saved_path, 0o600)
        return saved_name

    def open(self, name, mode='rb'):
        self._safe_path(name, must_exist=True)
        return super().open(name, mode)

    def delete(self, name):
        if self.receipt_root.is_symlink():
            raise SuspiciousFileOperation('Payment receipt directory cannot be a symbolic link.')
        if not self.receipt_root.exists():
            return None
        self._safe_path(name)
        return super().delete(name)

    def url(self, name):
        raise ValueError('Payment receipts are private and do not have public URLs.')


def receipt_upload_to(instance, filename):
    # Ignore every part of the client filename. It is not a trusted identifier.
    return f'{timezone.now():%Y/%m}/{secrets.token_hex(32)}.jpg'
