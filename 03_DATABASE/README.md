# Database

[Cartify file guide](../CARTIFY_FILE_GUIDE.md)

The active database is [ecommerce/db.sqlite3](../ecommerce/db.sqlite3). Find the SQLite path in
the `DATABASES` setting in [ecommerce/core/settings.py](../ecommerce/core/settings.py).
Models define the fields and relationships. Migration files record schema changes.
The `django_migrations` table records migrations applied to this database.

## Tables and models

| What to inspect | SQLite table | Source |
| --- | --- | --- |
| Users | `users_user` | [ecommerce/users/models.py](../ecommerce/users/models.py) |
| Products and alternate images | `catalog_product`, `catalog_productimage` | [ecommerce/catalog/models.py](../ecommerce/catalog/models.py) |
| Categories | `catalog_category` | [ecommerce/catalog/models.py](../ecommerce/catalog/models.py) |
| Orders and line items | `orders_order`, `orders_orderitem` | [ecommerce/orders/models.py](../ecommerce/orders/models.py) |
| Cart | `django_session` | [ecommerce/cart/cart.py](../ecommerce/cart/cart.py) |
| Coupons and redemption history | `promotions_coupon`, `promotions_couponusage` | [ecommerce/promotions/models.py](../ecommerce/promotions/models.py) |
| Daily coupons and Spin & Win | `promotions_dailycoupon`, `promotions_spinwheelspin` | [ecommerce/promotions/models.py](../ecommerce/promotions/models.py) |
| Delivery agents | `order_tracking_deliveryagent` | [ecommerce/order_tracking/models.py](../ecommerce/order_tracking/models.py) |
| Delivery tracking | `order_tracking_ordertracking`, `order_tracking_deliverylocation` | [ecommerce/order_tracking/models.py](../ecommerce/order_tracking/models.py) |
| Payments | `payments_payment` | [ecommerce/payments/models.py](../ecommerce/payments/models.py) |
| Gamification profiles | `gamification_gamificationprofile` | [ecommerce/gamification/models.py](../ecommerce/gamification/models.py) |

The cart is stored under the session's `cart` key. Session payloads
are encoded, so the `django_session` table shows session records
instead of a row for each item. Use the storefront Cart page to see the items
for your own browser session.

## View records in VS Code

1. In Extensions, find the recommended [SQLite Viewer](https://marketplace.visualstudio.com/items?itemName=qwtel.sqlite-viewer) by Florian Klampfer.
2. In Explorer, open `ecommerce/db.sqlite3` with SQLite Viewer using **Reopen Editor With** if needed. If the editor is unavailable for the `.sqlite3` extension, open the `.sqlite` snapshot created below using **File > Open File**.
3. Select a table from the table list. Use the column filters to find the records you need. The viewer displays a cached, read-only view. Make a fresh snapshot for a newer view of the data.
4. Keep the database and its snapshots on your machine. User, order, and session tables contain private data.

## Make a consistent backup

Run this from the workspace root in PowerShell. It uses Python's SQLite backup
API, writes a timestamped snapshot beside the workspace, and checks the copy.

```powershell
$stamp = Get-Date -Format yyyyMMdd-HHmmss-fff
$snapshot = Join-Path (Split-Path -Parent (Get-Location).Path) "Cartify-db-$stamp.sqlite"
.\.venv\Scripts\python.exe -c "import sqlite3, sys; from pathlib import Path; source = sqlite3.connect(Path('ecommerce/db.sqlite3').resolve().as_uri() + '?mode=ro', uri=True); target = sqlite3.connect(sys.argv[1]); source.backup(target); result = target.execute('PRAGMA integrity_check').fetchone(); target.close(); source.close(); sys.exit(0 if result == ('ok',) else 1)" $snapshot
if ($LASTEXITCODE -ne 0) { throw 'SQLite backup verification failed' }
Get-Item -LiteralPath $snapshot
```

## Migration folders

- [catalog](../ecommerce/catalog/migrations/)
- [users](../ecommerce/users/migrations/)
- [cart](../ecommerce/cart/migrations/)
- [orders](../ecommerce/orders/migrations/)
- [payments](../ecommerce/payments/migrations/)
- [promotions](../ecommerce/promotions/migrations/)
- [gamification](../ecommerce/gamification/migrations/)
- [order_tracking](../ecommerce/order_tracking/migrations/)
