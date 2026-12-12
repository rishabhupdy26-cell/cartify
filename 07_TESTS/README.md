# Tests

[Cartify file guide](../CARTIFY_FILE_GUIDE.md)

- [ecommerce/catalog/tests.py](../ecommerce/catalog/tests.py). catalog test module
- [ecommerce/users/tests.py](../ecommerce/users/tests.py). users test module
- [ecommerce/cart/tests.py](../ecommerce/cart/tests.py). cart test module
- [ecommerce/orders/tests.py](../ecommerce/orders/tests.py). orders test module
- [ecommerce/payments/tests.py](../ecommerce/payments/tests.py). payments test module
- [ecommerce/promotions/tests.py](../ecommerce/promotions/tests.py). promotions test module
- [ecommerce/gamification/tests.py](../ecommerce/gamification/tests.py). gamification test module

[ecommerce/users/management/commands/test_email.py](../ecommerce/users/management/commands/test_email.py) is a management
command for checking email delivery.

Run from the workspace root. Django's test runner uses a separate test database.

```powershell
Set-Location ecommerce
..\.venv\Scripts\python.exe manage.py check
..\.venv\Scripts\python.exe manage.py test
..\.venv\Scripts\python.exe manage.py test cart orders
```
