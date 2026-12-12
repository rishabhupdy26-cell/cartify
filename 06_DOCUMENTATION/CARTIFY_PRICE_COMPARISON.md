# Cartify AI Price Comparison

## What the system does

Open a product and select **AI Price Comparison**. Live mode starts with the Cartify checkout price, including an eligible flash sale or offer. The same page shows approved external offers from enabled, authorized feeds. Every external card displays its source observation time and separates listed price from delivered total. Missing shipping charges appear as unknown. Stale offers remain labelled in the table and leave the deal rankings, Gemini evidence, and alert engine.

- **Lowest Price** uses the lowest in-stock listed price. **Best Deal** uses the lowest known in-stock delivered total. **Best Value** uses the lowest known delivered total among offers rated at least four out of five. The value badge uses the published offer or product rating.
- Potential savings compare the highest and lowest eligible delivered totals. The calculator lets a shopper choose the two offers. Taxes, destination-specific delivery, and offer terms should be confirmed with the store.
- History charts show recorded daily observations, weekly means, or monthly means for the last 30, 90, or 365 days. External histories follow a listing variant. Cartify reuses its regular-price history and presents the current effective checkout price for today.
- The optional forecast shows estimates separately from recorded prices. It compares a recent linear trend with a last-observed-price baseline and selects the lower-error model for each horizon. Each backtest fits on earlier observations and scores a later target. It requires at least 60 observed days across 60 calendar days and five usable chronological folds per horizon. The range uses historical absolute residuals with a small floor. A signal appears when the range supports it. Sparse histories can qualify for one horizon before the other.
- Signed-in customers can save one alert per product, choose platforms and notification channels, pause it, or delete it. The target applies to verified delivered totals. An in-app notice is created once per threshold crossing. When every selected store again has an eligible offer above the target, the alert rearms. Email delivery uses the existing Django mail settings and retries failed deliveries up to three attempts.
- Gemini uses the existing Google Gen AI SDK, model, and deployment budget. The page sends only in-stock offer facts and a redacted question, shows the actual provider response, and handles provider failures. The chatbot tool adds the normal Cartify product card, a store-price summary, calculated savings, and a link to the full comparison. Exact figures come from Django and remain in the comparison panel.

## Local setup

From the repository root, with your existing virtual environment active:

~~~powershell
python -m pip install -r requirements.txt
cd ecommerce
python manage.py migrate
python manage.py check
python manage.py runserver
~~~

The new Python dependency is RapidFuzz. Django, requests, Pydantic, python-dotenv, and google-genai are existing dependencies. The frontend uses Chart.js 4.5.1 for the bar, history, and forecast charts. The sortable HTML table remains usable with the browser's chart resources unavailable. [Chart.js docs](https://www.chartjs.org/docs/latest/charts/line.html)

### Environment variables

Use the private repository-root .env or deployment environment. An example without secrets is in .env.example.

| Variable | Purpose |
| --- | --- |
| GEMINI_API_KEY | Existing Gemini credential for chat and offer analysis |
| GEMINI_MODEL | Existing configured model. Local verification used gemini-3.5-flash-lite |
| CHATBOT_DAILY_AI_LIMIT | Shared deployment-wide Gemini budget |
| MARKET_ENABLE_DEMO | Enables the explicit demonstration view and seed command. Defaults to false |
| MARKET_ENABLE_FORECAST | Enables forecasts after the history eligibility checks. Defaults to false |
| MARKET_ALERT_EMAIL_ENABLED | Enables the optional email channel. Defaults to false |
| MARKET_{PLATFORM}_FEED_URL | Public HTTPS endpoint for an authorized normalized JSON feed |
| MARKET_{PLATFORM}_FEED_TOKEN | Optional bearer token for the contracted feed |
| MARKET_{PLATFORM}_STORE_HOSTS | Additional comma-separated authorized landing-page domains |
| MARKET_{PLATFORM}_IMAGE_HOSTS | Additional comma-separated authorized image or logo CDN domains |
| MARKET_{PLATFORM}_LOGO_URL | Optional HTTPS logo URL permitted by the retailer or provider |
| GMAIL_EMAIL / GMAIL_APP_PASSWORD | Existing local Gmail SMTP settings if used for alerts |
| SMTP_HOST / SMTP_PORT / SMTP_USER / SMTP_PASSWORD / DEFAULT_FROM_EMAIL | Existing Render SMTP settings if used for alerts |

The built-in platform names for environment keys are AMAZON_INDIA, FLIPKART, CROMA, and RELIANCE_DIGITAL. Custom platform slugs can be registered in Django admin, using their uppercase underscore equivalents in environment keys. An existing disabled platform must be enabled in admin after assigning a feed. Review retailer terms for authorized display, links, image use, price freshness, and data retention, then set refresh and stale intervals accordingly. Direct platform integration requires an approved affiliate or data-provider account and a connector that exposes the following feed shape. [Amazon India Creators API](https://affiliate-program.amazon.in/creatorsapi/docs/en-us/introduction) · [Flipkart affiliate API overview](https://affiliate.flipkart.com/api-docs/af_overview.html)

### Feed contract

One GET per due platform returns application/json with an offers array, at most 500 records and 2 MB. Integrate any retailer pagination or authentication protocol in your authorized feed adapter. Each record represents one offer for one seller and one product variant. Use a persistent unique external_id for that seller and variant and a genuine pricing observation timestamp from the data source. Missing records age out by the configured stale window. Prefer INR strings with two or fewer fractional digits.

The following illustrates the schema with demonstration values and an example hostname:

~~~json
{
  "offers": [
    {
      "external_id": "sample-seller-ax4-128-black",
      "cartify_slug": "acme-ax4",
      "title": "Acme AX4 8GB 128GB Black",
      "currency": "INR",
      "price": "16999.00",
      "original_price": "18999.00",
      "shipping": "49.00",
      "availability": "in_stock",
      "observed_at": "2026-12-12T14:00:00+05:30",
      "url": "https://shop.example.com/products/ax4",
      "image_url": "https://images.example.com/ax4.jpg",
      "seller": "Example Seller",
      "rating": "4.40",
      "stock": 3,
      "delivery_date": "2026-12-16",
      "attributes": {
        "brand": "Acme",
        "model": "AX4",
        "ram": "8GB",
        "storage": "128GB",
        "colour": "Black",
        "condition": "new",
        "warranty": "12 months",
        "sku": "AX4-8-128-BLK",
        "category": "Smartphones",
        "specs": "USB-C, OLED display",
        "description": "Unlocked dual-SIM smartphone"
      }
    }
  ]
}
~~~

Required keys per row are external_id, title, currency, price, availability, observed_at, and url. Availability is in_stock, out_of_stock, or unknown. Use null or omit optional unknown numeric fields. Optional identity attributes include a valid GTIN when available. A matching cartify_slug narrows candidate selection. Strong matches still require compatible variants and evidence from a verified GTIN or brand and model. Django admin exposes candidates and the attributes that caused conflicts or require review.

A staff review is tied to the evidence it approved. If the catalog or listing identity changes, the old approval is withheld until the evidence is reassessed. Price updates maintain a unique latest offer per platform and mode, plus daily snapshots per listing variant.

### Operations

~~~powershell
python manage.py sync_market_prices
python manage.py sync_market_prices --platform amazon-india --force
python manage.py sync_market_prices --alerts-only
python manage.py seed_market_demo wireless-bluetooth-headphones
python manage.py test --noinput
python manage.py makemigrations --check --dry-run
~~~

Enable MARKET_ENABLE_DEMO for the seed command, then use **View demonstration** on the sample product. The demonstration includes four labelled sample stores, sample histories, and forecasts when enabled.

Schedule python manage.py sync_market_prices every 15 minutes in Windows Task Scheduler, a Linux scheduler, or a Render Cron Job. Use the ecommerce directory as the working directory. Database-backed due times and a claim enforce each platform's configured interval and a minimum 15-minute spacing for explicit refresh requests. Refresh Prices rechecks Cartify immediately and makes eligible retailer feeds due for their next worker run. In admin, select platforms and use **Queue eligible provider refreshes**. Review Price Sync Logs for HTTP failures, request counts, and rejected rows.

For Render, use the same release and PostgreSQL DATABASE_URL as the web service. Set DJANGO_SETTINGS_MODULE=core.settings_render, DJANGO_SECRET_KEY, and RENDER_EXTERNAL_HOSTNAME to the existing Django deployment values. Set the same approved feed and email variables where needed. A Python cron job can use pip install -r requirements-render.txt and the command cd ecommerce && python manage.py sync_market_prices, with schedule */15 * * * *. Apply migrations on the web release before enabling its cron. Render Cron is a separately configured billed service. The scheduled command has no Redis requirement. [Render Cron Jobs](https://render.com/docs/cronjobs)

## Architecture and change list

| Files | Responsibility |
| --- | --- |
| ecommerce/catalog/models.py, admin.py, migrations/0007* | Optional source identity on the existing product catalog |
| ecommerce/promotions/marketplace_models.py, marketplace_admin.py, models.py, admin.py, migrations/0008*, migrations/0009* | Shopping platforms, offers, approvals, daily history, customer alerts, notices, sync events, and admin review |
| ecommerce/promotions/price_compare/providers.py, matching.py, sync.py | Authorized feed ingestion, strict schemas, bounded retries, persistent source records, and variant-safe matching |
| ecommerce/promotions/price_compare/service.py, forecast.py, alerts.py | Decimal pricing, delivered ranking, combined history, optional backtests, and notification delivery |
| ecommerce/promotions/price_compare/ai.py, views.py, ecommerce/promotions/urls.py | Storefront pages, protected alert and refresh actions, and Gemini evidence |
| ecommerce/promotions/management/commands/ | Scheduled or manual refresh, alert checks, and sample data |
| ecommerce/shopping_assistant/capabilities.py, gemini.py, static/shopping_assistant/widget.js | Read-only Gemini tool, prompt grounding, and chat comparison panel |
| ecommerce/templates/price_compare/, ecommerce/templates/catalog/product_detail.html, ecommerce/templates/base.html, ecommerce/static/css/market-compare.css, ecommerce/static/js/market-compare.js | Product entry point, responsive comparison UI, charts, controls, and customer alerts |
| ecommerce/promotions/price_compare/test_comparison.py | Matching, ingestion, security, history, forecasts, alert, admin, and AI tests |
| requirements.txt, .env.example, ecommerce/core/settings.py | Dependency and environment settings |

## Validation and operating limits

- The local SQLite migration and Django system checks passed. The complete Django suite passed 111 tests, including 13 targeted comparison tests.
- The live Gemini endpoint received actual Cartify pricing for Wireless Bluetooth Headphones. With a single verified store, the answer accurately stated that it could not assess other retailers.
- The Gemini chatbot called the real comparison tool and returned the Cartify product card, the ₹4,999.00 delivered total, and a comparison link with no fallback. Chrome checks passed at desktop and 390-pixel mobile widths for the product-page entry, four labelled sample offers, sorting, savings, history filters, all three charts, scrollable tables, and dark mode.
- The authorized feed HTTP path was tested against mocked success, throttling, duplicates, and failure responses. No authorized retailer feed credentials were configured in this workspace, so external live quotes and end-to-end retailer API connectivity remain unverified.
- Email delivery and duplicate suppression were verified using the Django in-memory backend. Operational SMTP delivery depends on working credentials and an accessible SMTP server.
- Live rollout requires retailer authorization, provider feed configuration, and a running schedule. The local demo is opt-in. Local project and database backups were created before implementation under Cartify Backups/20261212-140512-price-comparison. The ZIP includes project files and media and excludes the private .env and installed dependency folders. SQLite passed integrity_check.

## College viva explanation

**Where do the prices come from?** Cartify's price comes from the same promotion-aware service that checkout uses. Retailer prices come from timestamped, authorized feeds. Django stores them as Decimal values.

**How do you know two listings describe the same product?** RapidFuzz compares titles while model, brand, GTIN, specifications, and variant attributes add evidence. Contradictory condition, storage, colour, warranty, or other verified attributes block approval. Admins can confirm uncertain compatible mappings. The storefront uses the same decision for charts, alerts, and chat.

**Where is the AI used?** Gemini reads the verified facts supplied by Django and explains them. Controlled function calling gives the chatbot access to the comparison service. Django computes the numbers, controls the links, and manages permissions. [Google Gemini API documentation](https://ai.google.dev/gemini-api/docs/get-started)

**How do you validate forecasts and alerts?** A forecast is backtested using only observations before each test date and compared against a last-price baseline. Alerts have an ownership check, an atomic state transition, and a durable notice. One notice is created per verified crossing. SMTP systems can deliver a duplicate after a process failure at the point of acceptance, independent of the application's notice deduplication.
