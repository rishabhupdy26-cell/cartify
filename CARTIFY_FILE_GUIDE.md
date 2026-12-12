# Cartify file guide

Open this workspace folder in VS Code. Start with a numbered folder and open its README, or use Ctrl+F here to find a feature or path. For Django commands, work from [ecommerce/](ecommerce/), the folder containing [manage.py](ecommerce/manage.py).

## Explorer shortcuts

- [01_BACKEND](./01_BACKEND/README.md) for backend.
- [02_FRONTEND](./02_FRONTEND/README.md) for frontend.
- [03_DATABASE](./03_DATABASE/README.md) for database.
- [04_MEDIA_AND_IMAGES](./04_MEDIA_AND_IMAGES/README.md) for media and images.
- [05_CONFIGURATION](./05_CONFIGURATION/README.md) for configuration.
- [06_DOCUMENTATION](./06_DOCUMENTATION/README.md) for documentation.
- [07_TESTS](./07_TESTS/README.md) for tests.

Python code, migrations, and tests are grouped by Django app. HTML lives in [templates/](ecommerce/templates/), CSS in [static/css/](ecommerce/static/css/), JavaScript in [static/js/](ecommerce/static/js/), and translation catalogs in [locale/](ecommerce/locale/). Uploaded media lives in [media/](ecommerce/media/) and bundled artwork in [static/images/](ecommerce/static/images/).

## Which file should I open?

| To change or inspect | Open |
| --- | --- |
| Header, navbar, footer, language selector | [ecommerce/templates/base.html](./ecommerce/templates/base.html) |
| Homepage layout and hero | [ecommerce/templates/catalog/_home_body.html](./ecommerce/templates/catalog/_home_body.html) |
| Product details | [ecommerce/templates/catalog/product_detail.html](./ecommerce/templates/catalog/product_detail.html) |
| Product and category fields | [ecommerce/catalog/models.py](./ecommerce/catalog/models.py) |
| Login and OTP behavior | [ecommerce/users/views.py](./ecommerce/users/views.py) |
| Cart and Buy Now behavior | [ecommerce/cart/views.py](./ecommerce/cart/views.py) |
| Cart session storage | [ecommerce/cart/cart.py](./ecommerce/cart/cart.py) |
| Wishlist behavior | [ecommerce/wishlist/utils.py](./ecommerce/wishlist/utils.py) |
| Checkout UI | [ecommerce/templates/orders/checkout.html](./ecommerce/templates/orders/checkout.html) |
| Checkout and order creation | [ecommerce/orders/views.py](./ecommerce/orders/views.py) |
| Payments | [ecommerce/payments/views.py](./ecommerce/payments/views.py) |
| Coupons and Spin & Win | [ecommerce/promotions/views.py](./ecommerce/promotions/views.py) |
| Promotion pricing logic | [ecommerce/promotions/pricing.py](./ecommerce/promotions/pricing.py) |
| Gamification points and rewards | [ecommerce/gamification/services.py](./ecommerce/gamification/services.py) |
| Order tracking backend | [ecommerce/order_tracking/views.py](./ecommerce/order_tracking/views.py) |
| Order tracking page | [ecommerce/templates/order_tracking/track_order.html](./ecommerce/templates/order_tracking/track_order.html) |
| Admin dashboard template | [ecommerce/templates/admin/adm_dashboard.html](./ecommerce/templates/admin/adm_dashboard.html) |
| Database and Django settings | [ecommerce/core/settings.py](./ecommerce/core/settings.py) |
| SQLite records | [ecommerce/db.sqlite3](./ecommerce/db.sqlite3) |
| Uploaded product images | [ecommerce/media/products/](./ecommerce/media/products/) |

## Searchable file index

Use Ctrl+F to search by the full path or the filename. Migration files are listed under their own apps. Uploaded images and historical report captures are indexed by folder.

| Path | Purpose |
| --- | --- |
| [.env.example](./.env.example) | Example environment configuration |
| [.gitignore](./.gitignore) | Ignore rules for local configuration and generated files |
| [.vscode/extensions.json](./.vscode/extensions.json) | SQLite Viewer workspace recommendation |
| [.vscode/settings.json](./.vscode/settings.json) | Workspace Explorer settings |
| [06_DOCUMENTATION/COMPLETION_STATUS.html](./06_DOCUMENTATION/COMPLETION_STATUS.html) | Historical completion report |
| [06_DOCUMENTATION/DEPLOY_PYTHONANYWHERE.md](./06_DOCUMENTATION/DEPLOY_PYTHONANYWHERE.md) | Deployment instructions |
| [06_DOCUMENTATION/PROJECT_STRUCTURE.md](./06_DOCUMENTATION/PROJECT_STRUCTURE.md) | Existing structure overview |
| [06_DOCUMENTATION/QUICK_REFERENCE.md](./06_DOCUMENTATION/QUICK_REFERENCE.md) | Quick command and feature reference |
| [06_DOCUMENTATION/report_assets/code_snippets.md](./06_DOCUMENTATION/report_assets/code_snippets.md) | Report code examples |
| [06_DOCUMENTATION/report_assets/debug-snapshots/](./06_DOCUMENTATION/report_assets/debug-snapshots/) | Archived troubleshooting captures |
| [06_DOCUMENTATION/report_assets/project_facts.md](./06_DOCUMENTATION/report_assets/project_facts.md) | Project facts for the report |
| [06_DOCUMENTATION/report_assets/screenshots/](./06_DOCUMENTATION/report_assets/screenshots/) | Report screenshots |
| [06_DOCUMENTATION/SETUP_GUIDE.md](./06_DOCUMENTATION/SETUP_GUIDE.md) | Setup instructions |
| [ecommerce/_add_new_translations.py](./ecommerce/_add_new_translations.py) | Existing maintenance or troubleshooting helper |
| [ecommerce/_build_all.py](./ecommerce/_build_all.py) | Existing maintenance or troubleshooting helper |
| [ecommerce/_build_i18n.py](./ecommerce/_build_i18n.py) | Existing maintenance or troubleshooting helper |
| [ecommerce/_extract_all_strings.py](./ecommerce/_extract_all_strings.py) | Existing maintenance or troubleshooting helper |
| [ecommerce/_extract_msgs.py](./ecommerce/_extract_msgs.py) | Existing maintenance or troubleshooting helper |
| [ecommerce/_gen_missing.py](./ecommerce/_gen_missing.py) | Existing maintenance or troubleshooting helper |
| [ecommerce/_inspect_change_form.py](./ecommerce/_inspect_change_form.py) | Existing maintenance or troubleshooting helper |
| [ecommerce/_rebuild_translations.py](./ecommerce/_rebuild_translations.py) | Existing maintenance or troubleshooting helper |
| [ecommerce/_render_cf.py](./ecommerce/_render_cf.py) | Existing maintenance or troubleshooting helper |
| [ecommerce/_td1.py](./ecommerce/_td1.py) | Existing maintenance or troubleshooting helper |
| [ecommerce/_td2.py](./ecommerce/_td2.py) | Existing maintenance or troubleshooting helper |
| [ecommerce/_td3.py](./ecommerce/_td3.py) | Existing maintenance or troubleshooting helper |
| [ecommerce/_td4.py](./ecommerce/_td4.py) | Existing maintenance or troubleshooting helper |
| [ecommerce/_td5.py](./ecommerce/_td5.py) | Existing maintenance or troubleshooting helper |
| [ecommerce/_td6.py](./ecommerce/_td6.py) | Existing maintenance or troubleshooting helper |
| [ecommerce/_td7.py](./ecommerce/_td7.py) | Existing maintenance or troubleshooting helper |
| [ecommerce/_translations.json](./ecommerce/_translations.json) | Translation helper data |
| [ecommerce/admin_dashboard/TODO_ADMIN_UI.md](./ecommerce/admin_dashboard/TODO_ADMIN_UI.md) | Admin interface notes |
| [ecommerce/cart/admin.py](./ecommerce/cart/admin.py) | Django admin registrations and customizations for cart |
| [ecommerce/cart/apps.py](./ecommerce/cart/apps.py) | Django app configuration for cart |
| [ecommerce/cart/cart.py](./ecommerce/cart/cart.py) | Session cart storage and operations |
| [ecommerce/cart/context_processors.py](./ecommerce/cart/context_processors.py) | Shared template context for cart |
| [ecommerce/cart/models.py](./ecommerce/cart/models.py) | Database model definitions for cart |
| [ecommerce/cart/tests.py](./ecommerce/cart/tests.py) | cart test module |
| [ecommerce/cart/urls.py](./ecommerce/cart/urls.py) | URL routes for cart |
| [ecommerce/cart/views.py](./ecommerce/cart/views.py) | Request handlers for cart |
| [ecommerce/catalog/admin.py](./ecommerce/catalog/admin.py) | Django admin registrations and customizations for catalog |
| [ecommerce/catalog/apps.py](./ecommerce/catalog/apps.py) | Django app configuration for catalog |
| [ecommerce/catalog/management/commands/seed_products.py](./ecommerce/catalog/management/commands/seed_products.py) | catalog management command |
| [ecommerce/catalog/migrations/0001_initial.py](./ecommerce/catalog/migrations/0001_initial.py) | catalog migration |
| [ecommerce/catalog/migrations/0002_productimage.py](./ecommerce/catalog/migrations/0002_productimage.py) | catalog migration |
| [ecommerce/catalog/migrations/0003_delete_productimage.py](./ecommerce/catalog/migrations/0003_delete_productimage.py) | catalog migration |
| [ecommerce/catalog/migrations/0004_productimage.py](./ecommerce/catalog/migrations/0004_productimage.py) | catalog migration |
| [ecommerce/catalog/migrations/0005_product_brand_product_features_pricehistory.py](./ecommerce/catalog/migrations/0005_product_brand_product_features_pricehistory.py) | catalog migration |
| [ecommerce/catalog/models.py](./ecommerce/catalog/models.py) | Product and category image upload paths |
| [ecommerce/catalog/models_pricehistory.py](./ecommerce/catalog/models_pricehistory.py) | Products, categories, storefront, product images, and price history |
| [ecommerce/catalog/models_productimage.py](./ecommerce/catalog/models_productimage.py) | Products, categories, storefront, product images, and price history |
| [ecommerce/catalog/tests.py](./ecommerce/catalog/tests.py) | catalog test module |
| [ecommerce/catalog/urls.py](./ecommerce/catalog/urls.py) | URL routes for catalog |
| [ecommerce/catalog/views.py](./ecommerce/catalog/views.py) | Request handlers for catalog |
| [ecommerce/core/asgi.py](./ecommerce/core/asgi.py) | ASGI application entry point |
| [ecommerce/core/settings.py](./ecommerce/core/settings.py) | Installed apps, database, templates, static and media paths, and environment loading |
| [ecommerce/core/urls.py](./ecommerce/core/urls.py) | Main URL routes |
| [ecommerce/core/wsgi.py](./ecommerce/core/wsgi.py) | WSGI application entry point |
| [ecommerce/create_admin.py](./ecommerce/create_admin.py) | Create admin.py |
| [ecommerce/db.sqlite3](./ecommerce/db.sqlite3) | Active local SQLite database |
| [ecommerce/gamification/admin.py](./ecommerce/gamification/admin.py) | Django admin registrations and customizations for gamification |
| [ecommerce/gamification/apps.py](./ecommerce/gamification/apps.py) | Django app configuration for gamification |
| [ecommerce/gamification/context_processors.py](./ecommerce/gamification/context_processors.py) | Shared template context for gamification |
| [ecommerce/gamification/management/commands/seed_gamification.py](./ecommerce/gamification/management/commands/seed_gamification.py) | gamification management command |
| [ecommerce/gamification/migrations/0001_initial.py](./ecommerce/gamification/migrations/0001_initial.py) | gamification migration |
| [ecommerce/gamification/models.py](./ecommerce/gamification/models.py) | Database model definitions for gamification |
| [ecommerce/gamification/services.py](./ecommerce/gamification/services.py) | Points, streaks, missions, and rewards logic |
| [ecommerce/gamification/signals.py](./ecommerce/gamification/signals.py) | Django signal handlers for gamification |
| [ecommerce/gamification/tests.py](./ecommerce/gamification/tests.py) | gamification test module |
| [ecommerce/gamification/urls.py](./ecommerce/gamification/urls.py) | URL routes for gamification |
| [ecommerce/gamification/views.py](./ecommerce/gamification/views.py) | Request handlers for gamification |
| [ecommerce/locale/](./ecommerce/locale/) | Translations by language. Edit django.po and compile to django.mo |
| [ecommerce/locale/bn/LC_MESSAGES/django.po](./ecommerce/locale/bn/LC_MESSAGES/django.po) | Translation source for bn |
| [ecommerce/locale/hi/LC_MESSAGES/django.po](./ecommerce/locale/hi/LC_MESSAGES/django.po) | Translation source for hi |
| [ecommerce/locale/kn/LC_MESSAGES/django.po](./ecommerce/locale/kn/LC_MESSAGES/django.po) | Translation source for kn |
| [ecommerce/locale/ml/LC_MESSAGES/django.po](./ecommerce/locale/ml/LC_MESSAGES/django.po) | Translation source for ml |
| [ecommerce/locale/mr/LC_MESSAGES/django.po](./ecommerce/locale/mr/LC_MESSAGES/django.po) | Translation source for mr |
| [ecommerce/locale/ta/LC_MESSAGES/django.po](./ecommerce/locale/ta/LC_MESSAGES/django.po) | Translation source for ta |
| [ecommerce/locale/te/LC_MESSAGES/django.po](./ecommerce/locale/te/LC_MESSAGES/django.po) | Translation source for te |
| [ecommerce/manage.py](./ecommerce/manage.py) | Django management command entry point |
| [ecommerce/media/](./ecommerce/media/) | Uploaded media root |
| [ecommerce/media/products/](./ecommerce/media/products/) | Existing uploads for product and alternate images |
| [ecommerce/order_tracking/admin.py](./ecommerce/order_tracking/admin.py) | Django admin registrations and customizations for order_tracking |
| [ecommerce/order_tracking/apps.py](./ecommerce/order_tracking/apps.py) | Django app configuration for order_tracking |
| [ecommerce/order_tracking/management/commands/seed_delivery_partners.py](./ecommerce/order_tracking/management/commands/seed_delivery_partners.py) | order_tracking management command |
| [ecommerce/order_tracking/migrations/0001_initial.py](./ecommerce/order_tracking/migrations/0001_initial.py) | order_tracking migration |
| [ecommerce/order_tracking/migrations/0002_alter_deliveryagent_options_deliveryagent_rating.py](./ecommerce/order_tracking/migrations/0002_alter_deliveryagent_options_deliveryagent_rating.py) | order_tracking migration |
| [ecommerce/order_tracking/models.py](./ecommerce/order_tracking/models.py) | Delivery agent photo upload path |
| [ecommerce/order_tracking/signals.py](./ecommerce/order_tracking/signals.py) | Django signal handlers for order_tracking |
| [ecommerce/order_tracking/urls.py](./ecommerce/order_tracking/urls.py) | URL routes for order_tracking |
| [ecommerce/order_tracking/views.py](./ecommerce/order_tracking/views.py) | Request handlers for order_tracking |
| [ecommerce/orders/admin.py](./ecommerce/orders/admin.py) | Django admin registrations and customizations for orders |
| [ecommerce/orders/apps.py](./ecommerce/orders/apps.py) | Django app configuration for orders |
| [ecommerce/orders/forms.py](./ecommerce/orders/forms.py) | Forms and validation for orders |
| [ecommerce/orders/migrations/0001_initial.py](./ecommerce/orders/migrations/0001_initial.py) | orders migration |
| [ecommerce/orders/migrations/0002_initial.py](./ecommerce/orders/migrations/0002_initial.py) | orders migration |
| [ecommerce/orders/migrations/0003_order_coupon_code_order_discount_amount.py](./ecommerce/orders/migrations/0003_order_coupon_code_order_discount_amount.py) | orders migration |
| [ecommerce/orders/migrations/0004_update_status_choices_and_data.py](./ecommerce/orders/migrations/0004_update_status_choices_and_data.py) | orders migration |
| [ecommerce/orders/models.py](./ecommerce/orders/models.py) | Database model definitions for orders |
| [ecommerce/orders/tests.py](./ecommerce/orders/tests.py) | orders test module |
| [ecommerce/orders/urls.py](./ecommerce/orders/urls.py) | URL routes for orders |
| [ecommerce/orders/views.py](./ecommerce/orders/views.py) | Request handlers for orders |
| [ecommerce/payments/admin.py](./ecommerce/payments/admin.py) | Django admin registrations and customizations for payments |
| [ecommerce/payments/apps.py](./ecommerce/payments/apps.py) | Django app configuration for payments |
| [ecommerce/payments/forms.py](./ecommerce/payments/forms.py) | Forms and validation for payments |
| [ecommerce/payments/migrations/0001_initial.py](./ecommerce/payments/migrations/0001_initial.py) | payments migration |
| [ecommerce/payments/models.py](./ecommerce/payments/models.py) | Database model definitions for payments |
| [ecommerce/payments/tests.py](./ecommerce/payments/tests.py) | payments test module |
| [ecommerce/payments/urls.py](./ecommerce/payments/urls.py) | URL routes for payments |
| [ecommerce/payments/views.py](./ecommerce/payments/views.py) | Request handlers for payments |
| [ecommerce/promotions/admin.py](./ecommerce/promotions/admin.py) | Django admin registrations and customizations for promotions |
| [ecommerce/promotions/apps.py](./ecommerce/promotions/apps.py) | Django app configuration for promotions |
| [ecommerce/promotions/context_processors.py](./ecommerce/promotions/context_processors.py) | Shared template context for promotions |
| [ecommerce/promotions/forms.py](./ecommerce/promotions/forms.py) | Forms and validation for promotions |
| [ecommerce/promotions/migrations/0001_initial.py](./ecommerce/promotions/migrations/0001_initial.py) | promotions migration |
| [ecommerce/promotions/migrations/0002_coupon_couponusage.py](./ecommerce/promotions/migrations/0002_coupon_couponusage.py) | promotions migration |
| [ecommerce/promotions/migrations/0003_wheelconfig_and_seed_rewards.py](./ecommerce/promotions/migrations/0003_wheelconfig_and_seed_rewards.py) | promotions migration |
| [ecommerce/promotions/migrations/0004_remove_spin_wheel.py](./ecommerce/promotions/migrations/0004_remove_spin_wheel.py) | promotions migration |
| [ecommerce/promotions/migrations/0005_spinwheelreward_wheelconfig_spinwheelspin.py](./ecommerce/promotions/migrations/0005_spinwheelreward_wheelconfig_spinwheelspin.py) | promotions migration |
| [ecommerce/promotions/migrations/0006_flashsale_fixed_price_validation.py](./ecommerce/promotions/migrations/0006_flashsale_fixed_price_validation.py) | promotions migration |
| [ecommerce/promotions/models.py](./ecommerce/promotions/models.py) | Database model definitions for promotions |
| [ecommerce/promotions/pricing.py](./ecommerce/promotions/pricing.py) | Promotion price calculations |
| [ecommerce/promotions/tests.py](./ecommerce/promotions/tests.py) | promotions test module |
| [ecommerce/promotions/urls.py](./ecommerce/promotions/urls.py) | URL routes for promotions |
| [ecommerce/promotions/views.py](./ecommerce/promotions/views.py) | Request handlers for promotions |
| [ecommerce/pythonanywhere_wsgi.py](./ecommerce/pythonanywhere_wsgi.py) | PythonAnywhere WSGI configuration |
| [ecommerce/README.md](./ecommerce/README.md) | Existing Django project notes |
| [ecommerce/setup.sh](./ecommerce/setup.sh) | Existing Django-root shell setup script |
| [ecommerce/static/css/](./ecommerce/static/css/) | Editable stylesheets |
| [ecommerce/static/css/flash_sales.css](./ecommerce/static/css/flash_sales.css) | Stylesheet for flash sales |
| [ecommerce/static/css/gamification.css](./ecommerce/static/css/gamification.css) | Stylesheet for gamification |
| [ecommerce/static/css/homepage.css](./ecommerce/static/css/homepage.css) | Stylesheet for homepage |
| [ecommerce/static/css/language_selector.css](./ecommerce/static/css/language_selector.css) | Stylesheet for language selector |
| [ecommerce/static/css/order_tracking.css](./ecommerce/static/css/order_tracking.css) | Stylesheet for order tracking |
| [ecommerce/static/css/promotions.css](./ecommerce/static/css/promotions.css) | Stylesheet for promotions |
| [ecommerce/static/css/spin_win.css](./ecommerce/static/css/spin_win.css) | Stylesheet for spin win |
| [ecommerce/static/css/theme.css](./ecommerce/static/css/theme.css) | Stylesheet for theme |
| [ecommerce/static/css/voice_search.css](./ecommerce/static/css/voice_search.css) | Stylesheet for voice search |
| [ecommerce/static/images/](./ecommerce/static/images/) | Storefront hero images and other bundled artwork |
| [ecommerce/static/js/](./ecommerce/static/js/) | Editable JavaScript |
| [ecommerce/static/js/cart_toast.js](./ecommerce/static/js/cart_toast.js) | Browser script for cart toast |
| [ecommerce/static/js/flash_sales.js](./ecommerce/static/js/flash_sales.js) | Browser script for flash sales |
| [ecommerce/static/js/gamification.js](./ecommerce/static/js/gamification.js) | Browser script for gamification |
| [ecommerce/static/js/homepage.js](./ecommerce/static/js/homepage.js) | Browser script for homepage |
| [ecommerce/static/js/order_tracking.js](./ecommerce/static/js/order_tracking.js) | Browser script for order tracking |
| [ecommerce/static/js/product_scan.js](./ecommerce/static/js/product_scan.js) | Browser script for product scan |
| [ecommerce/static/js/promotions.js](./ecommerce/static/js/promotions.js) | Browser script for promotions |
| [ecommerce/static/js/spin_win.js](./ecommerce/static/js/spin_win.js) | Browser script for spin win |
| [ecommerce/static/js/theme.js](./ecommerce/static/js/theme.js) | Browser script for theme |
| [ecommerce/static/js/voice_search.js](./ecommerce/static/js/voice_search.js) | Browser script for voice search |
| [ecommerce/templates/](./ecommerce/templates/) | All HTML templates by feature |
| [ecommerce/templates/admin/](./ecommerce/templates/admin/) | All admin overrides, including flash-sale tools |
| [ecommerce/templates/admin/adm_dashboard.html](./ecommerce/templates/admin/adm_dashboard.html) | Admin dashboard |
| [ecommerce/templates/admin/app_index.html](./ecommerce/templates/admin/app_index.html) | Template for app index |
| [ecommerce/templates/admin/base_site.html](./ecommerce/templates/admin/base_site.html) | Shared admin layout |
| [ecommerce/templates/admin/change_form.html](./ecommerce/templates/admin/change_form.html) | Admin edit form override |
| [ecommerce/templates/admin/delete_confirmation.html](./ecommerce/templates/admin/delete_confirmation.html) | Template for delete confirmation |
| [ecommerce/templates/admin/index.html](./ecommerce/templates/admin/index.html) | Template for index |
| [ecommerce/templates/admin/login.html](./ecommerce/templates/admin/login.html) | Admin login |
| [ecommerce/templates/admin/object_history.html](./ecommerce/templates/admin/object_history.html) | Template for object history |
| [ecommerce/templates/admin/promotions/flashsale/bulk_create.html](./ecommerce/templates/admin/promotions/flashsale/bulk_create.html) | Template for bulk create |
| [ecommerce/templates/admin/promotions/flashsale/change_list.html](./ecommerce/templates/admin/promotions/flashsale/change_list.html) | Template for change list |
| [ecommerce/templates/admin/submit_line.html](./ecommerce/templates/admin/submit_line.html) | Template for submit line |
| [ecommerce/templates/base.html](./ecommerce/templates/base.html) | Shared icons and Font Awesome stylesheet reference |
| [ecommerce/templates/cart/cart.html](./ecommerce/templates/cart/cart.html) | Cart page |
| [ecommerce/templates/catalog/_hero.html](./ecommerce/templates/catalog/_hero.html) | Homepage hero |
| [ecommerce/templates/catalog/_home_body.html](./ecommerce/templates/catalog/_home_body.html) | Homepage content |
| [ecommerce/templates/catalog/_product_card.html](./ecommerce/templates/catalog/_product_card.html) | Reusable product card |
| [ecommerce/templates/catalog/home.html](./ecommerce/templates/catalog/home.html) | Storefront homepage |
| [ecommerce/templates/catalog/product_detail.html](./ecommerce/templates/catalog/product_detail.html) | Product detail |
| [ecommerce/templates/catalog/product_list.html](./ecommerce/templates/catalog/product_list.html) | Product listings |
| [ecommerce/templates/gamification/dashboard.html](./ecommerce/templates/gamification/dashboard.html) | Template for dashboard |
| [ecommerce/templates/gamification/history.html](./ecommerce/templates/gamification/history.html) | Template for history |
| [ecommerce/templates/gamification/rewards.html](./ecommerce/templates/gamification/rewards.html) | Template for rewards |
| [ecommerce/templates/order_tracking/track_order.html](./ecommerce/templates/order_tracking/track_order.html) | Template for track order |
| [ecommerce/templates/orders/checkout.html](./ecommerce/templates/orders/checkout.html) | Checkout page |
| [ecommerce/templates/orders/my_orders.html](./ecommerce/templates/orders/my_orders.html) | Order history |
| [ecommerce/templates/orders/order_detail.html](./ecommerce/templates/orders/order_detail.html) | Template for order detail |
| [ecommerce/templates/orders/order_success.html](./ecommerce/templates/orders/order_success.html) | Template for order success |
| [ecommerce/templates/payments/payment.html](./ecommerce/templates/payments/payment.html) | Payment page |
| [ecommerce/templates/promotions/compare.html](./ecommerce/templates/promotions/compare.html) | Template for compare |
| [ecommerce/templates/promotions/flash_sales.html](./ecommerce/templates/promotions/flash_sales.html) | Template for flash sales |
| [ecommerce/templates/promotions/my_coupons.html](./ecommerce/templates/promotions/my_coupons.html) | Template for my coupons |
| [ecommerce/templates/promotions/offers.html](./ecommerce/templates/promotions/offers.html) | Template for offers |
| [ecommerce/templates/promotions/spin_win.html](./ecommerce/templates/promotions/spin_win.html) | Template for spin win |
| [ecommerce/templates/users/login.html](./ecommerce/templates/users/login.html) | Password login |
| [ecommerce/templates/users/otp_email.html](./ecommerce/templates/users/otp_email.html) | Template for otp email |
| [ecommerce/templates/users/otp_login.html](./ecommerce/templates/users/otp_login.html) | OTP login |
| [ecommerce/templates/users/otp_verify.html](./ecommerce/templates/users/otp_verify.html) | OTP verification |
| [ecommerce/templates/users/profile.html](./ecommerce/templates/users/profile.html) | Template for profile |
| [ecommerce/templates/users/register.html](./ecommerce/templates/users/register.html) | Template for register |
| [ecommerce/templates/wishlist/wishlist.html](./ecommerce/templates/wishlist/wishlist.html) | Template for wishlist |
| [ecommerce/TODO.md](./ecommerce/TODO.md) | Existing task list |
| [ecommerce/TODO_FEATURE_ROADMAP.md](./ecommerce/TODO_FEATURE_ROADMAP.md) | Feature roadmap |
| [ecommerce/users/admin.py](./ecommerce/users/admin.py) | Django admin registrations and customizations for users |
| [ecommerce/users/apps.py](./ecommerce/users/apps.py) | Django app configuration for users |
| [ecommerce/users/forms.py](./ecommerce/users/forms.py) | Forms and validation for users |
| [ecommerce/users/management/commands/test_email.py](./ecommerce/users/management/commands/test_email.py) | users management command |
| [ecommerce/users/migrations/0001_initial.py](./ecommerce/users/migrations/0001_initial.py) | users migration |
| [ecommerce/users/migrations/0002_otpverification.py](./ecommerce/users/migrations/0002_otpverification.py) | users migration |
| [ecommerce/users/migrations/0003_alter_otpverification_identifier.py](./ecommerce/users/migrations/0003_alter_otpverification_identifier.py) | users migration |
| [ecommerce/users/migrations/0004_secure_otp_storage.py](./ecommerce/users/migrations/0004_secure_otp_storage.py) | users migration |
| [ecommerce/users/models.py](./ecommerce/users/models.py) | User model and profile fields |
| [ecommerce/users/tests.py](./ecommerce/users/tests.py) | users test module |
| [ecommerce/users/urls.py](./ecommerce/users/urls.py) | URL routes for users |
| [ecommerce/users/views.py](./ecommerce/users/views.py) | Request handlers for users |
| [ecommerce/wishlist/apps.py](./ecommerce/wishlist/apps.py) | Django app configuration for wishlist |
| [ecommerce/wishlist/context_processors.py](./ecommerce/wishlist/context_processors.py) | Shared template context for wishlist |
| [ecommerce/wishlist/urls.py](./ecommerce/wishlist/urls.py) | URL routes for wishlist |
| [ecommerce/wishlist/utils.py](./ecommerce/wishlist/utils.py) | Feature helper functions for wishlist |
| [ecommerce/wishlist/views.py](./ecommerce/wishlist/views.py) | Request handlers for wishlist |
| [requirements.txt](./requirements.txt) | Python dependencies |
| [setup.bat](./setup.bat) | Windows setup script |
| [setup.sh](./setup.sh) | Shell setup script at the workspace root |
