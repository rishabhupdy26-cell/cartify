# Cartify business reports and analytics

## Open the module

Sign in to Cartify admin and select **Advanced reports and analytics**. The direct route is /admin/analytics/. Superusers can open it immediately. To grant access to another staff member, assign **Can view and export business analytics** (orders.view_business_analytics) directly or through a group. The dashboard, refresh, exports and Gemini requests all enforce this permission.

From an activated virtual environment at the project root:

~~~powershell
python -m pip install -r requirements.txt
cd ecommerce
python manage.py migrate orders
python manage.py check
python manage.py runserver
~~~

Django migration orders.0006 adds AnalyticsEvent and AnalyticsDelivery. It uses existing product, order, payment, coupon, customer, gallery and delivery relations. The local project and SQLite database were backed up before implementation and both copies were verified. The backup is in Downloads/Cartify Backups/20261213-021503-analytics.

## Reports and calculation rules

| Section | Data and method |
| --- | --- |
| Overview | Seventeen KPI cards with previous-window values when there is a comparable baseline. Count and money changes use relative percentage change. Rate-to-rate changes use percentage points (pp). |
| Sales and revenue | Orders are grouped by placement date in the configured Django timezone. Sales count eligible units sold. Recognised revenue uses delivered orders with cash-on-delivery or recorded paid online status, excluding failed, cancelled and flagged refunded payments. Gross checkout value includes recorded checkout discounts and reflects prices after merchandise markdowns. Financial rows separate open and cancelled value, checkout discounts, coupon discounts, and identifiable shipping. |
| Products and categories | Product units, orders, merchandise revenue, demand over time, potential associations between products in the same delivered order, approved ratings, catalog markdowns, views, wishlist adds and conversion. Category results include current stock, average catalog price, bestseller, growth and revenue share. Brand totals and top product charts use recorded order lines. Product, category, and brand filters allocate checkout discounts and identifiable shipping proportionally across the selected lines. |
| Customers | Registered accounts, signups, active, first-time and returning purchasers, repeat purchase rate, purchase frequency, retention, spending and RFM as of the selection end. RFM uses days since the most recent eligible purchase, eligible order frequency and recorded lifetime spend. State-level results use groups of at least five eligible orders. |
| Inventory | Current units, low stock from one to five units, out of stock, overstock using observed stock cover or a defined no-sales threshold, movement and restock suggestions based on a fourteen-day target. Stock cover divides current units by average daily eligible sales. |
| Orders and delivery | Order state and payment distribution, processing, completion and cancellation, overdue estimates, delivery partner summaries, and elapsed delivery time for recorded status changes. Existing estimates remain estimates. |
| Promotions | Personal coupon issues and expiry, shared coupon definitions, recorded redemptions and discounts, associated delivered order value, flash sale counters, offers, spins, reward points used and mission completions. Flash-sale units are existing campaign counters. |
| Shopping funnel | Ordered, anonymous-session stages from product view to cart, checkout, order placement and completion. The report tracks first movement between funnel steps and separately counts cart abandonment. Searches exclude common identifiers and show only repeated terms. Product links and successful actions are recorded by server-side storefront paths. |
| AI and forecast | Gemini receives only supporting aggregates and the redacted admin question. The dashboard displays authoritative figures and Gemini provides qualitative suggestions. Forecasting has an adapter for the planned AI Sales Prediction module, with actual-versus-predicted values, bounds and validation. |
| Reports and exports | Filtered PDF, Excel and CSV downloads. PDF has Cartify branding, window, generation time, executive summary, an available chart, tables, and page numbers. Excel has a KPI sheet, typed numbers, filters, freeze panes and sheets per report table. CSV and XLSX guard formula prefixes in text. |

Date presets cover today, yesterday, the last seven, thirty, and ninety days, this and last month, this year and custom dates. Hourly results support up to seven days. Custom selections support up to approximately three years. Product, category, brand, order status and payment method are supported. The previous window uses the same number of calendar days. Current-stock and current-catalog metrics have no historical snapshot for comparison. Account-wide or campaign-wide figures are unavailable in scopes that cannot be attributed reliably.

Product and category contribution excludes shipping. Order revenue includes identifiable shipping. Cartify snapshots the effective item price and checkout discount. Older data cannot reconstruct merchandise promotion discounts, refunds, prior stock balances, costs or profit. Cash-on-delivery revenue here is a storefront reporting rule based on delivered status. A separate settlement or accounting ledger would be needed for financial reconciliation that proves collection or refunds.

Charts provide readable table alternatives, tooltips, drill-down links on product and category charts, and PNG downloads for Chart.js canvas charts. The hourly heatmap is a keyboard-readable HTML table. The admin theme controls chart colours. Reports refresh through a cached endpoint and automatic polling pauses in hidden tabs. [Chart.js chart controls](https://www.chartjs.org/docs/latest/developers/api)

## Configuration and scheduling

- ANALYTICS_RECORD_EVENTS defaults to true. Set it to false to pause anonymous store event collection. Store events honour Do Not Track and Global Privacy Control and omit staff traffic, known bots and prefetches. The operational order-delivery transition is still recorded.
- ANALYTICS_CACHE_SECONDS and ANALYTICS_REFRESH_SECONDS default to 90. The existing Django cache is used. A shared cache can be configured separately if needed for a multi-process installation.
- Analytics event history starts at collection. Historical product views, searches, checkout journeys and delivery times are unavailable when no earlier record exists. Aggregate views do not display raw session identifiers.
- Existing GEMINI_API_KEY, GEMINI_MODEL and daily limits are reused. The provider receives aggregate report evidence and a redacted question, without SQL access, identifiers, customer contact details, addresses, search terms, or coupon codes. Unverified numeric claims are rejected. [Google Gemini API documentation](https://ai.google.dev/gemini-api/docs)
- ANALYTICS_REPORT_RECIPIENTS accepts comma-separated addresses for active staff with the analytics permission. The existing Django email backend is used only when a report command explicitly requests delivery.
- CARTIFY_SALES_FORECAST_PROVIDER optionally names an importable function. It receives an analytics Selection and returns None for insufficient data or a ForecastResult-compatible mapping. The forecast contains model_name, mae, validation_periods, and points with date, actual units, prediction, lower bound and upper bound. category_outlook and shortages are optional. Invalid results produce an unavailable state. The existing marketplace price forecast estimates prices and remains separate.

From the Django directory:

~~~powershell
# Print a daily summary without sending email
python manage.py analytics_report --period daily

# Save a weekly Excel report (the directory must exist)
python manage.py analytics_report --period weekly --output xlsx --directory .

# Send a completed-month PDF to configured authorised staff
python manage.py analytics_report --period monthly --send

# Send only when low stock, out-of-stock or a 25 percent revenue change is found
python manage.py analytics_report --period daily --alerts --change-threshold 25 --send

# Preview event retention
python manage.py analytics_retention --keep-days 365
~~~

Use Windows Task Scheduler or an existing cron service to execute those commands at the preferred cadence. Daily covers yesterday, weekly the previous complete Monday-to-Sunday week, and monthly the previous complete calendar month. Completed email deliveries are deduplicated per authorised recipient and report window. The retention command supports --apply to remove old store events while retaining delivery timestamps without anonymous correlations.

## Verification and college demonstration

All 122 Django tests passed. The suite checks recognised revenue and paid-order rules, cancelled-order exclusion, proportional discount and shipping allocation, access control, CSRF, event flow, delivery timestamps, CSV and Excel formula protection, PDF generation, report delivery deduplication, and unavailable forecasts. Email tests use Django’s local in-memory mail backend. The development installation generated each export format from actual database records and received a live Gemini response against aggregate evidence. A browser check used an isolated dataset to verify the admin KPI cards, manual AJAX refresh, Chart.js output, mobile layout, the hourly heatmap and export controls.

For a viva, explain how the same validated filters feed the report calculation, charts, tables and exports. Compare delivered revenue against cancelled and pending order value. Demonstrate a scoped product report and the office-document exports. Then open **AI business insights** and explain why the factual figures remain on the dashboard.
