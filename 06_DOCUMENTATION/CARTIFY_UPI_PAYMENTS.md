# Cartify UPI payments

Cartify now supports UPI Scan & Pay through a manually verified transfer. Signed-in customers see UPI at checkout when an administrator enables a receiving configuration. Cash on Delivery and the existing Razorpay sandbox remain available under their existing settings. The local card-number simulator was removed.

## Installation and local startup

Run these commands from the repository root in PowerShell. The example uses Cartify’s existing virtual environment.

```powershell
.\.venv-render\Scripts\python.exe -m pip install -r requirements.txt
.\.venv-render\Scripts\python.exe ecommerce/manage.py migrate payments
.\.venv-render\Scripts\python.exe ecommerce/manage.py check
.\.venv-render\Scripts\python.exe ecommerce/manage.py runserver 127.0.0.1:8772
```

The payments migration runs its dependent order migration. UPI adds `qrcode` for generated QR codes and `zxing-cpp` for upload validation. It reuses Pillow for safe image decoding, ReportLab for PDF receipts and reports, openpyxl for Excel reports, and the existing Google Gen AI integration. Existing Chart.js-powered analytics renders payment charts.

## Receiving configuration

The original PhonePe image for **RISHABH UPADHYAY** is stored unchanged as local database configuration **#1**, in `UPIConfiguration.qr_image`. It is available to signed-in owners through their active payment page after configuration is enabled. The file is backed up with the receiving configuration and is served through a controlled Django URL. The initial reservation lasts 15 minutes.

1. Go to **Admin → UPI Payment Management → Configure receiving QR**.
2. Open configuration **#1**. Confirm the QR belongs to the account authorised to receive Cartify payments and confirm the recipient shown in a compatible app before enabling it.
3. Check **Enabled** and the receiving-account confirmation. Leave **Verified UPI ID** blank to use the original PhonePe QR and have the customer enter the exact order amount.
4. If the account supports order-specific payments, enter the owner-verified merchant UPI ID. Cartify checks it against the original receiving QR and uses it for the amount-specific QR and **Pay via UPI App**. Device and app support determines whether the link opens a compatible app. The QR remains available in either mode. [Google Pay India UPI payment parameters](https://developers.google.com/pay/india/api/web/create-payment-method)
5. When rotating a configuration that already has orders, add a new receiving configuration and disable the previous one. The old account reference stays with its historical payments for reconciliation.

To import the original image on a clean database, run the following or add it through the admin. Import leaves the record disabled.

```powershell
.\.venv-render\Scripts\python.exe ecommerce/manage.py import_upi_qr 'C:\path\to\original-qr.png' --recipient 'RISHABH UPADHYAY'
```

## Verification and refunds

- Open **Admin → UPI Payment Management** and select a transfer. A delegated reviewer needs staff access and the **Can reconcile manual UPI payments** permission. Receiving configuration has separate Django model permissions.
- Compare the submitted reference with the **actual credit** in the designated receiving account. Select the matching submission, enter the credited amount, confirm the bank check, and add an audit note. Approval requires the exact reserved order amount and an unused reference.
- Use **Request additional information** to send customer-visible instructions. Internal review notes stay in the admin audit trail. The queue and admin notification bell show pending, duplicate and late submissions.
- Reconcile a late transfer or a bank-confirmed amount mismatch through the **Record late or mismatched credit** action. The order stays out of fulfilment and the credit is available for refund review. Screenshots and customer-entered references are supporting evidence.
- Customers can cancel a waiting order, retain evidence for reconciliation, or request a refund on a verified payment. Staff complete the refund in the banking or merchant app, then record the outgoing reference and exact amount. A failed or incomplete refund remains pending. The workflow supports full refunds, including full return of a mismatched credit.
- Customers see payment history, refund status, and printable PDF receipts in **My Payments**. Tracking is available after a verified order enters fulfilment.

## Timer, notifications and demo

- Cartify enforces expiry on the server. Viewing the payment or admin queue and checking affected cart stock releases expired unpaid reservations. Submitted payments retain their reservation while under review. Customers can still submit evidence of a transfer received after expiry.
- For expiry during periods without site traffic, schedule `python ecommerce/manage.py expire_upi` against the same database every minute. The command is safe to rerun. A recurring job was not installed on this machine or on Render.
- Set `CARTIFY_UPI_EMAIL=true` only after configuring the existing Django mail backend. Cartify sends generic notices for review and refund milestones. The payment page keeps the current status and activity.
- Set `CARTIFY_UPI_DEMO=true` to reveal **UPI Demo Mode** for superusers. Place a demo order, submit a reference such as `DEMO12345678`, then approve or reject it in the admin. Use a different `DEMO` reference when recording a simulated refund. The sample QR contains plain test text. Demo orders use the same workflow and receipt screens without affecting stock, rewards, coupon usage, fulfilment or live report totals.

## Architecture and data

1. **Checkout** uses Cartify’s signed checkout token, stock checks and Decimal pricing. Product-level sales and discounts and coupon or reward coupons feed the existing total. Cartify’s current pricing includes delivery and computes no separate tax. Checkout creates the order, line snapshots and UPI payment in one transaction.
2. **Payment** reuses the existing one-to-one order payment model. It holds the expected amount, expiry, verified amount, staff identity, unique bank and refund references, state and receipt. **UPIConfiguration** holds the versioned receiving details, original image and reservation duration.
3. **UPISubmission** keeps the customer’s timestamped evidence, notes and transaction reference. Screenshots are size-checked, decoded and re-encoded, stored in the database, and downloaded only through staff authorisation. A fingerprint makes identical resubmissions idempotent. **PaymentAudit** keeps the actor, action, time and review notes.
4. **Approval** locks records, confirms the order, marks the payment paid, generates one PDF and awards the existing order points. Expiry releases product and flash sale reservations once. Fulfilment uses the existing order status workflow.
5. **Reports** group verified credits and actual refunds by their corresponding dates. Daily, weekly and monthly views include method choice, pending amounts, approval rate and time to verification. Open **Business Analytics → Payments** for charts and CSV, Excel or PDF downloads. Order revenue and UPI cash movement have different recognition dates and should be read as separate measures.
6. **Gemini** can request the logged-in customer’s status, supporting receipt link and general payment instructions. The payment panel reads from Django, and the Gemini tool reply carries only the availability signal. Payment actions remain in Cartify and are controlled by the customer or authorised reviewer.

## Verification performed

- Applied the order and payment migrations to the local SQLite database. Django system checks and migration drift checks passed.
- The original 720 × 1401 PhonePe image decoded as one UPI receiving QR with no preset amount. The imported image was verified byte for byte against the attachment.
- All 130 Django tests passed against a disposable SQLite test database. UPI tests covered static and generated QR codes, exact amount, app-link construction, COD, coupons and rewards, duplicate checkout and verification, expiry and stock release, private evidence, reviewer permissions, CSRF, manual refunds, receipt PDF, notifications and report exports. Chatbot tests exercised the configured tool using a mocked Gemini response.
- Checked the demo in a browser at desktop and approximately 390 px mobile widths, including dark mode, QR rendering and countdown. Submitted a demo reference and verified that it displayed **Pending verification**.
- Real transfers, device-native UPI app launches, live email delivery and new requests to the Gemini API were outside the test run. Device compatibility and the receiving account’s optional dynamic-payment capability still need validation by the merchant. The locally imported receiving configuration remains disabled until verified by the merchant. Render was not updated in this task.

## Changed files

| Area | Files |
| --- | --- |
| Configuration | `.env.example`, `requirements.txt`, `ecommerce/core/urls.py` |
| Payment processing | `ecommerce/payments/models.py`, `upi.py`, `upi_views.py`, `urls.py`, `views.py`, `razorpay.py`, `receipts.py`, `reporting.py`. Removed `forms.py`, which contained the simulated card input. |
| Payment administration | `ecommerce/payments/admin.py`, `admin_urls.py`, `management/__init__.py`, `management/commands/__init__.py`, `management/commands/import_upi_qr.py`, `management/commands/expire_upi.py` |
| Checkout and fulfilment | `ecommerce/cart/views.py`, `ecommerce/orders/admin.py`, `models.py`, `views.py`, `ecommerce/order_tracking/signals.py`, `views.py` |
| Analytics and notifications | `ecommerce/orders/analytics/events.py`, `metrics.py`, `reports.py`, `ecommerce/promotions/apps.py`, `context_processors.py` |
| Migrations | `ecommerce/orders/migrations/0007_order_payment_demo_orderitem_original_unit_price_and_more.py`, `ecommerce/payments/migrations/0003_upisubmission_alter_payment_options_and_more.py` |
| Assistant | `ecommerce/shopping_assistant/capabilities.py`, `gemini.py`, `static/shopping_assistant/widget.js` |
| Customer interface | `ecommerce/templates/orders/checkout.html`, `my_orders.html`, `order_detail.html`, `ecommerce/templates/payments/payment.html`, `upi.html`, `history.html`, `ecommerce/templates/users/profile.html`, `ecommerce/static/css/upi-payment.css`, `ecommerce/static/js/upi-payment.js` |
| Admin interface | `ecommerce/templates/admin/index.html`, `upi_dashboard.html`, `upi_review.html` |
| Tests and report | `ecommerce/payments/test_upi.py`, `ecommerce/promotions/tests.py`, `ecommerce/shopping_assistant/tests.py`, `06_DOCUMENTATION/CARTIFY_UPI_PAYMENTS.md` |

## Backup and viva

The pre-change backup includes a verified project ZIP and a verified SQLite snapshot in `C:\Users\rishabh\Downloads\Cartify Backups\20261213-191721-upi`. The ZIP excludes environment secrets and generated dependencies.

For the viva, show the UPI demo checkout, submit a test reference, and open the admin review page. Point out that Cartify’s order holds inventory while the review is pending. Approve the demo, open the PDF through My Payments, then demonstrate a refund and show the Payments report. Explain that the customer’s reference identifies a transfer for review, and the merchant’s independently verified bank credit determines whether the order can be confirmed.
