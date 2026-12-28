# Cartify recommendations and business reports

## Storefront

The home page, product details and cart share [one ranking function](../catalog/recommendations.py). The assistant uses it for general picks and keeps its existing structured search for constrained requests. Ranking runs locally in Django. It does not need an API key, model download or background worker.

1. Start with active, in-stock items outside inactive categories. Remove the open product and anything in the cart.
2. Where activity is permitted, exclude the last eight viewed items and up to twelve items from the signed-in shopper’s most recent eligible purchase lines. Use their categories as signals. A cart item adds six points, one of the three latest views adds three, older views add one, and a purchase line adds two. The assistant can also use wishlist categories. These are ranking weights, not customer-facing confidence scores.
3. On a product page, prefer the same category and brand. Rank by category interest, then price proximity within the open category. Break ties with units sold on eligible orders, featured status and recency. New visitors get the public ranking. If nothing qualifies, hide the section.
4. Fetch images and active promotions in batches. Use the same effective-price rules as the cart. Checkout remains responsible for final availability and prices.

The activity guard respects the existing event switch, DNT, Global Privacy Control, staff, prefetch and bot exclusions. With activity disabled, the current product can still guide related picks and cart items stay excluded. No new history table or persistent profile is created.

## Staff reports

Open **Admin → Advanced reports and analytics** at `/admin/analytics/`. An active staff account needs `orders.view_business_analytics` or superuser access. The same checks protect refresh, downloads and the existing insights endpoint.

| Measure | Meaning |
| --- | --- |
| Orders | All matching non-demo orders by local placement date, including cancellations. The end date is inclusive. |
| Units sold | Quantities on delivered COD or paid orders. Excludes failed, cancelled, fully refunded and partially refunded payment statuses. Free replacement shipments do not count as purchases. |
| Revenue | Eligible order totals after checkout discounts, including shipping, minus verified item refunds attributed to the original order period. A verified item refund reduces revenue while the original delivered unit count remains. |
| Product and category revenue | Merchandise value after prorated discounts and verified item refunds, excluding shipping. Deleted product lines appear under archived products in unfiltered totals. |
| Buyers | Distinct non-staff registered accounts with eligible purchases during the window. Guest orders are counted separately. Account registrations and lifetime segments have separate scopes. |
| Stock | Current active inventory. The report separates zero stock and low stock (1–5). The admin notification list retains its broader 0–20 warning range. |

Use **Export report** to carry the date and scope filters into the existing CSV, Excel and PDF downloads. Table search and paging affect only the screen. Reports use the existing cache (90 seconds by default). **Refresh** requests a recalculation subject to the refresh limit. The chart data tables are available even if the Chart.js CDN is unavailable.

## Sales estimates

An explicitly configured `CARTIFY_SALES_FORECAST_PROVIDER` takes precedence. The [provider contract](../orders/analytics/forecast.py) validates dates, units, ranges and evaluation fields. Invalid or insufficient provider output shows an unavailable state. Cartify’s product price forecasts are separate.

With no provider, select **Last 90 days**. The local baseline needs a history beginning by the start of the last 42 complete days and at least two days with eligible sales in each seven-day block. It excludes the current partial day. Each estimate averages the four prior matching weekdays. Bounds are their observed minimum and maximum.

The last 14 complete days form a rolling backtest. Mean absolute error is in units. Weighted absolute percentage error divides total absolute error by total actual units and stays unavailable if that denominator is zero. Only windows reaching yesterday produce seven forward estimates. Earlier windows show historical evaluation only. These retrospective figures use current delivery status, so late deliveries and corrections can change them. They are not stored point-in-time forecasts.

## Local verification

Use the project’s local development environment with SQLite and test email settings. No schema change or new dependency is required.

```sh
cd ecommerce
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test catalog orders.analytics
```

- Visit home in a fresh session. Open an in-stock product, return home and check the ranked picks. Use a local test cart to verify that its products are excluded. Repeat with DNT enabled in a fresh session.
- Test narrow and desktop widths. Tab through product links, comparison controls, filters and chart data. Confirm that wide tables scroll within their panels.
- Try a non-staff account and staff without analytics permission. Verify that neither can read the dashboard, refresh endpoint or downloads.
- With authorised local staff, compare a known date range with its order lines. Check cancellations, refunds, customer totals, stock and a category export. Select a period without orders to check the empty state. Try the sales forecast with sparse and sufficient history.

## File map

All paths are relative to `ecommerce/`.

| Area | Files |
| --- | --- |
| Ranking and store pages | [catalog/recommendations.py](../catalog/recommendations.py), [catalog/views.py](../catalog/views.py), [shopping_assistant/shop.py](../shopping_assistant/shop.py) |
| Pricing and cart | [promotions/pricing.py](../promotions/pricing.py), [cart/cart.py](../cart/cart.py), [cart/views.py](../cart/views.py), [cart/context_processors.py](../cart/context_processors.py) |
| Store templates | [catalog templates](../templates/catalog/) including `_recommendations.html`, `_home_body.html`, `home.html`, `product_detail.html` and `product_list.html`, plus [cart.html](../templates/cart/cart.html) and [recommendations.css](../static/css/recommendations.css) |
| Report logic | [orders/analytics](../orders/analytics/) including `events.py`, `filters.py`, `metrics.py`, `reports.py`, `views.py`, `forecast.py` and `exports.py` |
| Admin overview | [promotions/apps.py](../promotions/apps.py) and [adm_dashboard.html](../templates/admin/adm_dashboard.html) |
| Reporting interface | [dashboard.html](../templates/admin/business_analytics/dashboard.html), [metric.html](../templates/admin/business_analytics/metric.html), [results.html](../templates/admin/business_analytics/results.html), [business-analytics.css](../static/css/business-analytics.css) and [business-analytics.js](../static/js/business-analytics.js) |
| Tests | [catalog/test_recommendations.py](../catalog/test_recommendations.py) and [orders/analytics/test_reports.py](../orders/analytics/test_reports.py) |
| Guide | [docs/recommendations-and-reports.md](recommendations-and-reports.md) |
