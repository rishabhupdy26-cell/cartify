# Backend

[Cartify file guide](../CARTIFY_FILE_GUIDE.md)

Find the feature below, then open the file for the part you want to change.

## Products, categories, storefront, product images, and price history

[models.py](../ecommerce/catalog/models.py) | [views.py](../ecommerce/catalog/views.py) | [urls.py](../ecommerce/catalog/urls.py) | [admin.py](../ecommerce/catalog/admin.py) | [apps.py](../ecommerce/catalog/apps.py)

## Accounts, login, registration, profile, and OTP

[models.py](../ecommerce/users/models.py) | [views.py](../ecommerce/users/views.py) | [urls.py](../ecommerce/users/urls.py) | [forms.py](../ecommerce/users/forms.py) | [admin.py](../ecommerce/users/admin.py) | [apps.py](../ecommerce/users/apps.py)

## Session cart and Buy Now

[models.py](../ecommerce/cart/models.py) | [views.py](../ecommerce/cart/views.py) | [urls.py](../ecommerce/cart/urls.py) | [admin.py](../ecommerce/cart/admin.py) | [cart.py](../ecommerce/cart/cart.py) | [context_processors.py](../ecommerce/cart/context_processors.py) | [apps.py](../ecommerce/cart/apps.py)

## Session wishlist

[views.py](../ecommerce/wishlist/views.py) | [urls.py](../ecommerce/wishlist/urls.py) | [utils.py](../ecommerce/wishlist/utils.py) | [context_processors.py](../ecommerce/wishlist/context_processors.py) | [apps.py](../ecommerce/wishlist/apps.py)

## Checkout, orders, and order items

[models.py](../ecommerce/orders/models.py) | [views.py](../ecommerce/orders/views.py) | [urls.py](../ecommerce/orders/urls.py) | [forms.py](../ecommerce/orders/forms.py) | [admin.py](../ecommerce/orders/admin.py) | [apps.py](../ecommerce/orders/apps.py)

## Payment flow and records

[models.py](../ecommerce/payments/models.py) | [views.py](../ecommerce/payments/views.py) | [urls.py](../ecommerce/payments/urls.py) | [forms.py](../ecommerce/payments/forms.py) | [admin.py](../ecommerce/payments/admin.py) | [apps.py](../ecommerce/payments/apps.py)

## Coupons, flash sales, Spin & Win, and comparisons

[models.py](../ecommerce/promotions/models.py) | [views.py](../ecommerce/promotions/views.py) | [urls.py](../ecommerce/promotions/urls.py) | [forms.py](../ecommerce/promotions/forms.py) | [admin.py](../ecommerce/promotions/admin.py) | [pricing.py](../ecommerce/promotions/pricing.py) | [context_processors.py](../ecommerce/promotions/context_processors.py) | [apps.py](../ecommerce/promotions/apps.py)

## Points, streaks, missions, and rewards

[models.py](../ecommerce/gamification/models.py) | [views.py](../ecommerce/gamification/views.py) | [urls.py](../ecommerce/gamification/urls.py) | [admin.py](../ecommerce/gamification/admin.py) | [services.py](../ecommerce/gamification/services.py) | [signals.py](../ecommerce/gamification/signals.py) | [context_processors.py](../ecommerce/gamification/context_processors.py) | [apps.py](../ecommerce/gamification/apps.py)

## Delivery agents, locations, and order tracking

[models.py](../ecommerce/order_tracking/models.py) | [views.py](../ecommerce/order_tracking/views.py) | [urls.py](../ecommerce/order_tracking/urls.py) | [admin.py](../ecommerce/order_tracking/admin.py) | [signals.py](../ecommerce/order_tracking/signals.py) | [apps.py](../ecommerce/order_tracking/apps.py)

## Management helpers

- [ecommerce/manage.py](../ecommerce/manage.py). Django command entry point
- [ecommerce/catalog/management/commands/seed_products.py](../ecommerce/catalog/management/commands/seed_products.py). Product seed command
- [ecommerce/gamification/management/commands/seed_gamification.py](../ecommerce/gamification/management/commands/seed_gamification.py). Gamification seed command
- [ecommerce/order_tracking/management/commands/seed_delivery_partners.py](../ecommerce/order_tracking/management/commands/seed_delivery_partners.py). Delivery partner seed command
- [ecommerce/create_admin.py](../ecommerce/create_admin.py). Existing standalone admin setup helper
