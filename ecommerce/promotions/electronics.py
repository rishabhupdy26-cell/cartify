from catalog.models import Category


# Existing stores may have a flat Electronics category. In that case, group
# the current catalog by product names until a more specific category is added.
DEAL_CATEGORIES = (
    ('laptops', 'Laptops', 'laptop', ('laptop', 'notebook', 'macbook')),
    ('mobiles', 'Mobiles', 'mobile-screen', ('mobile', 'smartphone', 'iphone')),
    ('headphones', 'Headphones', 'headphones', ('headphone', 'earbud', 'headset')),
    ('monitors', 'Monitors', 'desktop', ('monitor', 'display')),
    ('cameras', 'Cameras', 'camera', ('camera', 'webcam', 'dslr')),
    ('smartwatches', 'Smartwatches', 'clock', ('smartwatch', 'smart watch', 'fitness tracker')),
    ('gaming', 'Gaming', 'gamepad', ('gaming', 'console', 'controller')),
    ('audio', 'Audio', 'volume-high', ('audio', 'speaker', 'soundbar', 'microphone')),
    ('accessories', 'Accessories', 'plug', ('accessor', 'cable', 'charger', 'hub', 'power bank', 'keyboard', 'mouse', 'adapter')),
    ('storage', 'Storage', 'hard-drive', ('storage', 'ssd', 'hard drive', 'memory card', 'flash drive')),
)


def electronics_catalog():
    categories = list(Category.objects.filter(is_active=True).values('id', 'parent_id', 'slug', 'name'))
    scoped = {row['id']: row['name'] for row in categories if row['slug'] == 'electronics'}
    remaining = [row for row in categories if row['id'] not in scoped]
    while True:
        children = [row for row in remaining if row['parent_id'] in scoped]
        if not children:
            break
        for row in children:
            scoped[row['id']] = f"{scoped[row['parent_id']]} {row['name']}"
            remaining.remove(row)
    return scoped


def deal_groups(product, catalog):
    category = catalog.get(product.category_id, '').lower().replace('-', ' ')
    product_name = product.name.lower().replace('-', ' ')
    for label_source in (category, product_name):
        matches = [
            key for key, _, _, terms in DEAL_CATEGORIES
            if any(term in label_source for term in terms)
        ]
        if matches:
            return matches
    return ['accessories']
