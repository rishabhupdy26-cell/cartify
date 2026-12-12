# Cartify

Cartify is a Django storefront with a product catalog, cart, checkout, order tracking, and an admin dashboard. See the [Django project guide](ecommerce/README.md) for local setup.

## Render deployment

Connect this repository as a Render Blueprint. The Blueprint runs a free Docker web service in Singapore. Supply a `DATABASE_URL` for a dedicated PostgreSQL database. For Neon, use a connection string with `sslmode=require`. Render generates `DJANGO_SECRET_KEY`.

At startup the app applies migrations and loads the bundled 50-product catalog if the catalog is empty. The Docker image includes the catalog photos and collected static files. Render checks `/healthz/`, which verifies that PostgreSQL responds.

Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, and `DEFAULT_FROM_EMAIL` to enable email OTP. The Render free plan blocks Gmail SMTP on port 587, so use an SMTP relay that supports STARTTLS on port 2525. Card and UPI checkout require Cartify's `RAZORPAY_TEST_KEY_ID` and `RAZORPAY_TEST_KEY_SECRET`. The free service filesystem is ephemeral, so new admin-uploaded images need persistent media storage for use beyond the bundled catalog.
