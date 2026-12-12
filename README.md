# Cartify

Cartify is a Django storefront with a product catalog, cart, checkout, order tracking, and an admin dashboard. See the [Django project guide](ecommerce/README.md) for local setup.

The [Cartify AI Assistant implementation report](06_DOCUMENTATION/CARTIFY_AI_ASSISTANT.md) covers Gemini configuration, the admin dashboard, and verification.
The [100-question functional report](06_DOCUMENTATION/CARTIFY_ASSISTANT_100_QUESTION_REPORT.md) records each expected behavior, actual reply, and test status.

## Render deployment

Connect this repository as a Render Blueprint. The Blueprint runs a free Docker web service in Singapore. Supply a `DATABASE_URL` for a dedicated PostgreSQL database. For Neon, use a connection string with `sslmode=require`. Render generates `DJANGO_SECRET_KEY`.

At startup the app applies migrations and loads the bundled 50-product catalog if the catalog is empty. The Docker image includes the catalog photos and collected static files. Render checks `/healthz/`, which verifies that PostgreSQL responds.

On free Render, configure an SMTP relay that supports STARTTLS on port 2525. Set `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, and `DEFAULT_FROM_EMAIL` in Render. Use the relay's verified sender for `DEFAULT_FROM_EMAIL`. `SMTP_PORT` defaults to `2525` when a relay host is set. Gmail SMTP on port 587 requires a paid Render instance. Configure Gmail with `GMAIL_EMAIL` and `GMAIL_APP_PASSWORD` and leave `SMTP_HOST` blank.

Card and UPI checkout require Cartify's `RAZORPAY_TEST_KEY_ID` and `RAZORPAY_TEST_KEY_SECRET`. The free service filesystem is ephemeral, so new admin-uploaded images need persistent media storage for use beyond the bundled catalog.
