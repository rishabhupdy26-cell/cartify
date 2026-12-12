import hashlib
import json
import re
import unicodedata

from rapidfuzz import fuzz


VARIANTS = ('brand', 'model', 'gtin', 'ram', 'storage', 'colour', 'condition', 'warranty')
KEYS = (*VARIANTS, 'sku', 'category', 'specs', 'description')
COLOURS = r'black|white|blue|red|green|silver|grey|gray|gold|purple|pink|orange|yellow|brown|beige'
ALIASES = {'color': 'colour', 'model number': 'model', 'model no': 'model', 'ean': 'gtin',
           'internal storage': 'storage', 'rom': 'storage', 'memory': 'ram'}


def norm(value):
    value = unicodedata.normalize('NFKC', str(value)).casefold()
    value = re.sub(r'(\d)\s+(gb|tb|mb)\b', r'\1\2', value)
    return ' '.join(re.findall(r'\w+', value))


def identity(title, supplied, features=''):
    values = {}
    for line in features.splitlines():
        key, _, value = line.partition(':')
        if value:
            key = norm(key)
            values[ALIASES.get(key, key)] = value
    if isinstance(supplied, dict):
        for key, value in supplied.items():
            if isinstance(value, (str, int)) and not isinstance(value, bool):
                key = norm(key)
                values[ALIASES.get(key, key)] = value
    result = {key: norm(values[key]) for key in KEYS if key in values and norm(values[key])}
    text = norm(title)
    capacities = re.search(r'(\d+(?:gb|tb)) (?:ram )?(?:and )?(\d+(?:gb|tb))(?: storage)?', text)
    if capacities:
        result.setdefault('ram', capacities[1])
        result.setdefault('storage', capacities[2])
    elif len(amounts := re.findall(r'\b(\d+)(gb|tb)\b', text)) == 1:
        size, unit = amounts[0]
        if unit == 'tb' or (int(size) >= 32 and not re.search(r'\b(?:ram|memory)\b', text)):
            result.setdefault('storage', size + unit)
    for dimension in ('ram', 'storage'):
        amount = re.search(rf'(\d+(?:gb|tb)) {dimension}\b|\b{dimension} (\d+(?:gb|tb))', text)
        if amount:
            result.setdefault(dimension, amount[1] or amount[2])
        known = result.get(dimension, '')
        amount = re.search(r'\b(\d+)(gb|tb)\b', known)
        if amount:
            result[dimension] = f'{int(amount[1]) * (1024 if amount[2] == "tb" else 1)}gb'
    colours = set(re.findall(rf'\b({COLOURS})\b', result.get('colour', text)))
    if len(colours) == 1:
        colour = colours.pop()
        result['colour'] = colour.replace('gray', 'grey')
    if 'gtin' in result:
        gtin = re.sub(r'\D', '', result['gtin'])
        if len(gtin) in (8, 12, 13, 14) and sum(
            int(digit) * (3 if index % 2 else 1) for index, digit in enumerate(reversed(gtin))
        ) % 10 == 0:
            result['gtin'] = gtin.zfill(14)
        else:
            result.pop('gtin')
    if 'model' in result:
        result['model'] = result['model'].replace(' ', '')
    warranty = result.get('warranty', '')
    period = re.search(r'\b(\d+)\s*(years?|months?)\b', warranty)
    if period:
        result['warranty'] = f'{int(period[1]) * (12 if period[2].startswith("year") else 1)} months'
    if 'condition' not in result:
        condition = re.search(r'\b(refurbished|renewed|used|open box|pre owned)\b', text)
        if condition:
            result['condition'] = condition[1]
    condition = result.get('condition', '')
    result['condition'] = {'renewed': 'refurbished', 'pre owned': 'used', 'brand new': 'new'}.get(condition, condition)
    return result


def local_identity(product):
    supplied = {'brand': product.brand, 'condition': 'new', 'description': product.description[:1500],
                'category': product.category.name if product.category_id else ''}
    if isinstance(product.comparison_attributes, dict):
        supplied.update(product.comparison_attributes)
    return identity(product.name, supplied, product.features)


def variant_key(listing):
    attrs = {key: listing.identity[key] for key in (*VARIANTS, 'sku') if listing.identity.get(key)}
    return hashlib.sha256(json.dumps([norm(listing.title), attrs], sort_keys=True).encode()).hexdigest()


def evaluate(product, external_title, external_identity):
    local = local_identity(product)
    external = external_identity
    shared = [key for key in VARIANTS if local.get(key) and external.get(key)]
    conflicts = [key for key in shared if local[key] != external[key]]
    missing = [key for key in ('ram', 'storage', 'colour', 'condition', 'warranty')
               if bool(local.get(key)) != bool(external.get(key))]
    title = fuzz.token_sort_ratio(norm(product.name), norm(external_title))
    specs = fuzz.token_set_ratio(local['specs'], external['specs']) if local.get('specs') and external.get('specs') else None
    description = fuzz.token_set_ratio(local['description'], external['description']) if local.get('description') and external.get('description') else None
    same_category = bool(local.get('category') and local.get('category') == external.get('category'))
    same_sku = bool(local.get('sku') and local.get('sku') == external.get('sku'))
    gtin = 'gtin' in shared and 'gtin' not in conflicts
    model_brand = {'model', 'brand'}.issubset(shared) and not conflicts
    score = round(title * .64 + (6 if same_category else 0) + (6 if same_sku else 0) +
                  (specs or 0) * .08 + (description or 0) * .04 + len(shared) * 3)
    if conflicts or ((title < 55 or score < 50) and not (gtin or model_brand)):
        status, score = 'rejected', min(score, 49)
    elif gtin and external.get('condition') == local.get('condition') and not missing:
        status, score = 'approved', max(score, 98)
    elif model_brand and title >= 86 and not missing and external.get('condition'):
        status, score = 'approved', max(score, 91)
    else:
        status, score = 'review', min(score, 90)
    evidence = {'conflicts': conflicts, 'missing_variant_fields': missing,
                'title_similarity': round(title), 'gtin_match': gtin, 'brand_model_match': model_brand,
                'sku_match': same_sku, 'category_match': same_category,
                'specification_similarity': specs, 'description_similarity': description}
    fingerprint = hashlib.sha256(json.dumps(
        [norm(product.name), local, norm(external_title), external], sort_keys=True,
    ).encode()).hexdigest()
    return status, min(score, 100), evidence, fingerprint
