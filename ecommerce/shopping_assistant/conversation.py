"""Input limits and privacy boundaries for the Gemini conversation."""

import re
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

from .shop import ORDER_REF


MAX_TEXT = 1200
MAX_UPLOAD = 4 * 1024 * 1024
EMAIL = re.compile(r'\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b', re.I)
PHONE = re.compile(r'(?<!\w)(?:\+91[-\s]?)?\d(?:[-\s]?\d){9,17}(?!\w)')
SECRET = re.compile(r'(?i)\b(?:password|passcode|cvv|otp|api[_ -]?key|pin)\s*(?:is|=|:|#)\s*[^\s,;]+')
PRIVATE_REF = re.compile(r'\b(?:LUCKY-[A-Z0-9]{4,}|ORD\d{4,})\b', re.I)
PROMO_CODE = re.compile(r'(?i)\b(?:coupon|discount|promo) code\s*(?:is|=|:|#)\s*[a-z0-9_-]+')
API_TOKEN = re.compile(r"\b(?:AIza[\w-]{25,}|AQ\.[\w-]{30,})\b|\bBearer\s+[^\s,;]+", re.I)


def redact(text):
    for pattern in (EMAIL, SECRET, PHONE, ORDER_REF, PRIVATE_REF, PROMO_CODE, API_TOKEN):
        text = pattern.sub('[private detail]', text)
    return text


def prepare_image(upload):
    if not upload:
        return None
    if upload.size > MAX_UPLOAD:
        raise ValueError('Choose a JPEG, PNG, or WebP image smaller than 4 MB.')
    try:
        with Image.open(upload) as source:
            if source.format not in ('JPEG', 'PNG', 'WEBP') or source.width * source.height > 16_000_000:
                raise ValueError('Choose a JPEG, PNG, or WebP image up to 16 megapixels.')
            photo = ImageOps.exif_transpose(source).convert('RGB')
            photo.thumbnail((1024, 1024))
            buffer = BytesIO()
            photo.save(buffer, format='JPEG', quality=80)
            return buffer.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError('This image could not be read. Choose a valid JPEG, PNG, or WebP image.') from exc
