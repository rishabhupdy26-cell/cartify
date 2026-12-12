import ipaddress
import json
import os
import socket
import time
from datetime import date, datetime, timedelta, timezone as utc_zone
from decimal import Decimal
from email.utils import parsedate_to_datetime
from math import ceil
from typing import Literal
from urllib.parse import urlsplit

import requests
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.utils import timezone
from pydantic import BaseModel, ConfigDict, Field, ValidationError as SchemaError, field_validator, model_validator

from .matching import identity


BUILTINS = {
    'amazon-india': ('Amazon India', 'a', ('amazon.in',)),
    'flipkart': ('Flipkart', 'F', ('flipkart.com',)),
    'croma': ('Croma', 'C', ('croma.com',)),
    'reliance-digital': ('Reliance Digital', 'RD', ('reliancedigital.in',)),
}
MAX_RESPONSE = 2_000_000
RETRYABLE = {408, 429, 500, 502, 503, 504}


class FeedError(Exception):
    def __init__(self, message, retry_after=0):
        super().__init__(message)
        self.retry_after = retry_after


def env_value(slug, suffix):
    return os.environ.get(f'MARKET_{slug.upper().replace("-", "_")}_{suffix}', '').strip()


def host_matches(host, domains):
    return any(host == domain or host.endswith('.' + domain) for domain in domains)


def https_url(value):
    try:
        URLValidator(schemes=['https'])(value)
        url = urlsplit(value)
        if (url.username or url.password or url.port not in (None, 443)
                or url.hostname is None or url.fragment or '\\' in value):
            raise ValueError
        return url
    except (ValidationError, ValueError) as exc:
        raise FeedError('Invalid HTTPS URL') from exc


def public_feed_url(value):
    url = https_url(value)
    if url.query:
        raise FeedError('Use the bearer token for feed authentication')
    try:
        ipaddress.ip_address(url.hostname)
    except ValueError:
        pass
    else:
        raise FeedError('Feed must use a public DNS hostname')
    try:
        addresses = socket.getaddrinfo(url.hostname, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise FeedError('Feed hostname resolution failed') from exc
    if not addresses or any(not ipaddress.ip_address(result[4][0]).is_global for result in addresses):
        raise FeedError('Feed hostname must resolve only to public addresses')
    return value


def published_url(slug, value, image=False):
    if not value:
        return ''
    domains = BUILTINS.get(slug, (None, None, ()))[2]
    extra = env_value(slug, 'IMAGE_HOSTS' if image else 'STORE_HOSTS')
    allowed = [*domains, *(host.strip().lower() for host in extra.split(',') if host.strip())]
    if not host_matches(https_url(value).hostname, allowed):
        raise FeedError('Listing URL host is not approved')
    return value


def platform_logo(slug):
    try:
        return published_url(slug, env_value(slug, 'LOGO_URL'), image=True)
    except FeedError:
        return ''


def retry_seconds(header):
    if re_match := header.strip()[:100]:
        try:
            if re_match.isascii() and re_match.isdecimal():
                return min(int(re_match), 86400)
            when = parsedate_to_datetime(re_match)
            if when.tzinfo is None:
                when = when.replace(tzinfo=utc_zone.utc)
            return min(86400, max(0, ceil((when - timezone.now()).total_seconds())))
        except (ValueError, OverflowError):
            return 0
    return 0


class Quote(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    external_id: str = Field(min_length=1, max_length=160)
    title: str = Field(min_length=1, max_length=300)
    cartify_slug: str = Field(default='', max_length=300, pattern=r'^[a-zA-Z0-9_-]*$')
    currency: Literal['INR']
    url: str = Field(min_length=1, max_length=1000)
    image_url: str = Field(default='', max_length=1000)
    seller: str = Field(default='', max_length=150)
    attributes: dict[str, str] = Field(default_factory=dict, max_length=30)
    rating: Decimal | None = Field(default=None, ge=0, le=5, decimal_places=2)
    price: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    original_price: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    shipping: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    availability: Literal['in_stock', 'out_of_stock', 'unknown']
    stock: int | None = Field(default=None, ge=0, le=1_000_000, strict=True)
    delivery_date: date | None = None
    observed_at: datetime

    @field_validator('attributes')
    @classmethod
    def bound_attributes(cls, values):
        if any(len(key) > 48 or len(value) > 1500 for key, value in values.items()):
            raise ValueError('Attribute exceeds size limit')
        return values

    @model_validator(mode='after')
    def validate_facts(self):
        if self.original_price is not None and self.original_price < self.price:
            raise ValueError('Original price is lower than selling price')
        if self.shipping is not None and self.price + self.shipping > Decimal('99999999.99'):
            raise ValueError('Total exceeds supported currency range')
        if not timezone.is_aware(self.observed_at) or self.observed_at > timezone.now() + timedelta(minutes=2):
            raise ValueError('Observation timestamp must be timezone-aware and current or historical')
        if self.stock is not None and ((self.stock == 0 and self.availability == 'in_stock') or
                                       (self.stock > 0 and self.availability == 'out_of_stock')):
            raise ValueError('Stock and availability are inconsistent')
        return self

    def fields(self, slug):
        data = self.model_dump(exclude={'external_id', 'cartify_slug', 'currency', 'attributes'})
        data['identity'] = identity(self.title, self.attributes)
        data['url'] = published_url(slug, self.url)
        data['image_url'] = published_url(slug, self.image_url, image=True)
        return data


def fetch_payload(slug, log):
    configured = env_value(slug, 'FEED_URL')
    if not configured:
        raise FeedError('No authorized feed configured')
    url = public_feed_url(configured)
    token = env_value(slug, 'FEED_TOKEN')
    headers = {'Accept': 'application/json'}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    with requests.Session() as session:
        session.trust_env = False
        for attempt in range(3):
            log.requests += 1
            log.save(update_fields=['requests'])
            try:
                with session.get(url, headers=headers, allow_redirects=False, timeout=(4, 6), stream=True) as response:
                    if response.status_code in RETRYABLE:
                        delay = retry_seconds(response.headers.get('Retry-After', ''))
                        if attempt == 2 or delay > 4:
                            raise FeedError(f'Provider HTTP {response.status_code}', retry_after=delay)
                        time.sleep(max(2 ** attempt, delay))
                        continue
                    if response.status_code != 200:
                        raise FeedError(f'Provider HTTP {response.status_code}')
                    if 'application/json' not in response.headers.get('Content-Type', '').lower():
                        raise FeedError('Provider response is not JSON')
                    data = bytearray()
                    deadline = time.monotonic() + 12
                    for chunk in response.iter_content(16_384):
                        data.extend(chunk)
                        if len(data) > MAX_RESPONSE or time.monotonic() > deadline:
                            raise FeedError('Provider response exceeds size or time limit')
                payload = json.loads(data, parse_float=Decimal)
                if not isinstance(payload, dict) or not isinstance(payload.get('offers'), list) or len(payload['offers']) > 500:
                    raise FeedError('Provider response must include at most 500 offers')
                return payload['offers']
            except (requests.ConnectionError, requests.Timeout) as exc:
                if attempt == 2:
                    raise FeedError('Provider connection failed') from exc
                time.sleep(2 ** attempt)
            except (ValueError, RecursionError, requests.RequestException) as exc:
                raise FeedError('Invalid provider response') from exc
    raise FeedError('Provider request failed')


def parse_quote(slug, row):
    try:
        quote = Quote.model_validate(row)
        return quote, quote.fields(slug)
    except SchemaError as exc:
        raise FeedError('Offer failed schema validation') from exc
