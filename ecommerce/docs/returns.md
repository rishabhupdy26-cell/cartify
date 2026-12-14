# Cartify after-sales implementation

## Local setup

Use Python 3.13 and the Django 5.2 environment. The existing .venv has an older incompatible Django. The commands below start in the repository root in PowerShell. The requirements now explicitly include cryptography for encrypted COD refund destinations, alongside Django, Pillow, ReportLab, openpyxl and google-genai.

```powershell
.\.venv-render\Scripts\python.exe -m pip install -r requirements-render.txt
Set-Location ecommerce
$python = '..\.venv-render\Scripts\python.exe'
& $python manage.py check
& $python manage.py migrate
& $python manage.py test --noinput
& $python manage.py runserver 127.0.0.1:8000
```

Keep project archives and SQLite backups private. The archive includes private local configuration. Keep it private. The database is a separate consistent SQLite copy. The archive excludes virtual environments, previous backups and the separately copied SQLite file. The backup covers local development data.

## Walkthrough

1. In Django admin, use Orders > Return policies. Leave both selectors blank for the store policy, or select a category or product. A product overrides its category. Without a rule the window is seven days from delivery. Change-of-mind returns and shipping refunds default off.
2. Use a real order status transition to Delivered. For a historic order missing the completion event, a trusted administrator can enter an actual timestamp in Delivery records. An exception deadline can extend the window. Restrict these permissions to managers.
3. Open My Orders or the eligible items section on My returns & refunds. Select Return / Replace Item. Choose the item and quantity, give a reason and photos, select refund or replacement, choose a previous delivery address and preferred pickup day, and review before confirming. Physical issues require evidence. The next seven dates are preferences. Staff confirm the date and agent manually. Contact support for a change. The staff member can reschedule before collection. Use the case page for the tracking timeline, cancellation when permitted, documents and support.
4. Staff use Dashboard > Returns, replacements & refunds. Grant staff the orders.change_returnrequest permission for the queue, orders.inspect_return for pass/fail, orders.verify_return for refunds and orders.view_business_analytics for reports. Order management and policy editing have their normal separate Django permissions. Operators cannot approve their own requests.
5. Select review, request information or approve, assign an active delivery agent and date, record collection or failed attempts, receipt and inspection. Document all inspection checks. Only verified working and undamaged items marked sellable increase stock. Other accepted units are counted separately under Inspection outcome.
6. After inspection create the free replacement and update its order through the regular Orders admin. Shipped and delivered updates feed the case automatically. Finish the case in the queue. If approval is blocked by a stock shortage, a buyer with a refundable policy can opt into refund review before approval.
7. For a refund, review original payment and inspect the item. Advance to approved and pending. For cash on delivery (COD), the customer enters the same receiving UPI ID twice on the case page. It is encrypted using a case-specific key derived from Django’s secret. Keep the secret stable while destinations are pending. Only a permitted verifier can see it during processing. It is cleared at verification. For an original UPI payment reconcile with the original payer. Advance to processing before transferring. Verify the original collection and check for an existing transfer before paying manually through the authorised banking app. Record the exact outgoing reference, amount and verification checkbox only once confirmed. The recorded time is the staff verification time. A verified receipt becomes available to the buyer. Cartify never moves money. A failed transfer can be retried after reconciliation.
8. In Advanced reports select Returns and refunds, choose dates, grain and filters, then export CSV, Excel or PDF. Revenue recognises verified item refunds against the original order period. UPI cash flow uses the verification date. Refresh cached analytics after changes. Return rates use accepted units divided by delivered units. Staff AI receives aggregate counts and rates, excluding messages, photos, names of customers and transfer references.

## Configuration

Use existing email settings and GEMINI_API_KEY / GEMINI_MODEL on the backend. RETURN_SUPPORT_EMAIL is optional and should be a public help address. With no address the contact link posts a private case message. RESTORE_VALID_DAILY_COUPON=true permits release of a still-valid, unused daily coupon on a full verified refund. By default no coupon is restored. Schedule the following command hourly through the deployed scheduler for one reminder per delayed stage after 48 hours.

```powershell
& $python manage.py return_reminders
```

The web service sends best-effort status mail after database commit. Configure a shared Django cache for multi-worker throttling. The admin bell shows outstanding stages. Staff can also open order support conversations from the queue. The storefront bell links to unread customer updates. A signed-in customer can mark them read. Open return history and tracking pages periodically check for new events while idle. Reloading displays the latest committed state.

## Isolated viva mode

Run these commands from ecommerce. Use only loopback. The seed command generates new random demo passwords on every run and adds a sample order. Use separate browser profiles for the two accounts. Demo-only refund references must begin with DEMO and include digits, for example DEMO90001234. Do not transfer funds.

```powershell
& $python manage.py migrate --settings=core.return_demo
& $python manage.py return_demo --settings=core.return_demo
& $python manage.py runserver 127.0.0.1:8011 --settings=core.return_demo
```

Demo settings use a separate SQLite file, sessions, media and in-memory mail. The demonstration is local and does not contribute to real analytics. The workflow uses the same service methods. For the viva, explain how a return identifies individual units of an original order line. A locked transaction reserves those units, allocates the actual paid price in paise, checks each step and appends an audit event. A stock movement happens only at a valid transition. A separate refund ledger proves which transfer was verified. The receipt reads that ledger. Gemini can retrieve private information for the authenticated buyer, while actions remain explicit form submissions.

## Architecture and files

Paths below are relative to ecommerce except the two repository exclusions.

- orders/aftercare.py, orders/models.py, orders/migrations/0008_aftercare.py and 0009_shipment_events.py define ReturnPolicy, DeliveryRecord, ReturnRequest, ReturnEvent, ReturnEvidence and RefundTransaction. Each request points to one OrderItem, its units and customer, with manual pickup details and an optional unique replacement Order. Events hold timestamps, actor, stock changes and inspection data. Evidence is stored privately in the database after decoding and re-encoding. Refunds have a one-to-one request link and unique bank reference.
- orders/return_service.py owns eligibility, allocation, transitions, evidence validation, stock, point adjustments, mail and payment checks. orders/return_views.py, orders/urls.py, orders/admin.py and orders/templatetags/{__init__,aftercare}.py handle forms, role checks, policy administration, PDFs and links.
- templates/orders/{returns,return_links,my_orders,order_detail}.html, templates/base.html, templates/admin/index.html, templates/catalog/product_detail.html and templates/payments/upi.html supply customer and management screens.
- payments/{upi,reporting}.py, promotions/context_processors.py, shopping_assistant/{capabilities,gemini,shop}.py and orders/analytics/{metrics,reports,insights}.py connect existing services.
- core/settings.py adds two optional settings. core/return_demo.py and orders/management/commands/{return_demo,return_reminders}.py provide demo configuration and commands. Root .dockerignore and .gitignore exclude demo data.
- orders/test_aftercare.py covers after-sales workflows. orders/analytics/test_reports.py fixes an early-morning fixture that could place an order after its delivery. docs/returns.md is this report.

## Dashboard redesign and modified files

The old history query found only submitted requests. Eligible purchases have their own query now. It uses recorded delivery times, policy deadlines, extensions, past requests for each unit, payment eligibility and replacement stock. Products with no verified delivery date show a reason in My Orders. An empty history needs no search form.

- `orders/aftercare.py` and `orders/migrations/0010_aftercare_dashboard.py` extend existing records with a unique submission token, private order messages, read state and refund destination data. Apply the migration with the normal migrate command above.
- `orders/return_service.py`, `orders/return_views.py`, `orders/views.py`, `orders/urls.py` and `orders/templatetags/aftercare.py` implement eligibility, tracking, support, customer and staff actions, invoices, updates and submission checks.
- `templates/orders/` contains updated `my_orders.html`, `order_detail.html`, `returns.html` and `return_links.html`, plus new `aftercare_base.html`, `item_image.html`, `order_card.html`, `return_action.html`, `return_detail.html`, `return_photos.html`, `return_wizard.html` and `support.html`.
- `static/css/aftercare.css`, `static/js/aftercare.js`, `templates/_store_header.html`, `templates/users/profile.html` and `templates/catalog/product_detail.html` provide responsive layouts, step navigation, photo previews, estimates, status updates, entry points and the expandable product policy badge.
- `shopping_assistant/shop.py` uses the authenticated read-only returns tool for remaining days, request lookup, outcomes and tracking. Cartify displays private results locally. The model cannot change a request or transfer funds.
- `orders/test_aftercare.py` covers the workflow. The root `requirements.txt` declares cryptography. This guide is `docs/returns.md`.

## Verification and limits

The full local suite passed 150 tests. The 20 after-sales tests also passed against a temporary PostgreSQL 17 database. The release rehearsal used the staged application with Render settings for static file collection, deployment checks, migrations, catalogue startup, the homepage and anonymous redirect. Django found no migration drift. The isolated tests cover order ownership, deadlines, partial quantities, duplicate submission, photos, approvals and rejections, pickup changes, inspection, stock, linked orders, payment verification, secure destinations, notifications, document exports and the assistant tool.

Chrome used local demo records at 1440 px in light mode and 375 px in dark mode. Both runs checked the empty account, eligible products, orders, request steps, tracking, admin queue and product badge without horizontal overflow. A two-unit partial return showed INR 1919.60 and a one-unit replacement showed INR 0.00 due. Both submissions included images. Django client requests completed the staff workflows and checked request, pickup, replacement and refund PDFs.

No real customer orders, payments or transfers were used for the test transactions. Mail used test delivery. No live Gemini generation, external bank, courier or load test was performed. Pickup and transfer verification are manual. Staff must reconcile the external ledger before retrying. Photos increase database size. Reports may lag by the configured cache TTL.

The catalogue has no structured variant stock, so replacements use the same SKU. Checkout stores item prices and a combined discount without separate taxes or direct point tender. The service uses those recorded amounts and treats any positive residual as shipping when opted in. No guessed tax or point redemption is credited. Spin and promotion discounts remain allocated. Already spent points are never made negative and remaining reversal amounts are logged for review. Purchase points reduce spendable balance, leaving lifetime XP unchanged. Fully refunded purchases adjust unclaimed purchase missions when a linked award exists. Claimed missions and promotional coupon reissues require manual review. Policy changes apply to existing orders. The system has no external pickup capacity feed or guaranteed completion date.
