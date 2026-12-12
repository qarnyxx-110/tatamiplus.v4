import re


_DIGIT_TRANSLATION = str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789')


def normalize_iranian_phone(value):
	phone = ''.join(str(value).translate(_DIGIT_TRANSLATION).split())
	phone = re.sub(r'[()\-]', '', phone)
	if phone.startswith('+98'):
		phone = '0' + phone[3:]
	elif phone.startswith('0098'):
		phone = '0' + phone[4:]
	elif phone.startswith('98') and len(phone) == 12:
		phone = '0' + phone[2:]
	if not re.fullmatch(r'09\d{9}', phone):
		raise ValueError('شمارهٔ همراه باید با قالب 09xxxxxxxxx وارد شود.')
	return phone


def normalize_gym_phone(value):
    """Normalize Iranian 11-digit club phone numbers (mobile or landline).

    This is intentionally separate from normalize_iranian_phone so existing
    account/OTP validation keeps exactly the same behavior.
    """
    import re as _tp_gym_re

    translation = str.maketrans(
        '۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩',
        '01234567890123456789',
    )
    phone = ''.join(str(value).translate(translation).split())
    phone = _tp_gym_re.sub(r'[()\-]', '', phone)
    if phone.startswith('+98'):
        phone = '0' + phone[3:]
    elif phone.startswith('0098'):
        phone = '0' + phone[4:]
    elif phone.startswith('98') and len(phone) == 12:
        phone = '0' + phone[2:]
    if not _tp_gym_re.fullmatch(r'0\d{10}', phone):
        raise ValueError('شمارهٔ باشگاه باید ۱۱ رقم و با قالب 0xxxxxxxxx وارد شود.')
    return phone

