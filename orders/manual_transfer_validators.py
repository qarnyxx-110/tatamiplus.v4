import re

from django.core.exceptions import ValidationError


_DIGIT_TRANSLATION = str.maketrans(
    '۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩',
    '01234567890123456789',
)


def normalize_card_number(value):
    value = (value or '').translate(_DIGIT_TRANSLATION)
    value = re.sub(r'[\s-]', '', value)
    if not re.fullmatch(r'\d{16}', value):
        raise ValidationError('شماره کارت باید ۱۶ رقم باشد.')
    if len(set(value)) == 1:
        raise ValidationError('شماره کارت معتبر نیست.')
    if not luhn_is_valid(value):
        raise ValidationError('شماره کارت معتبر نیست.')
    return value


def luhn_is_valid(value):
    digits = [int(char) for char in value]
    checksum = 0
    parity = len(digits) % 2
    for index, digit in enumerate(digits):
        if index % 2 == parity:
            digit *= 2
            if digit > 9:
                digit -= 9
        checksum += digit
    return checksum % 10 == 0


def normalize_iranian_iban(value):
    value = (value or '').translate(_DIGIT_TRANSLATION).upper()
    value = re.sub(r'[\s-]', '', value)
    if not re.fullmatch(r'IR\d{24}', value):
        raise ValidationError('شماره شبا باید با IR شروع شود و ۲۴ رقم داشته باشد.')

    rearranged = value[4:] + value[:4]
    numeric = ''.join(str(ord(char) - 55) if char.isalpha() else char for char in rearranged)
    if int(numeric) % 97 != 1:
        raise ValidationError('شماره شبا معتبر نیست.')
    return value
