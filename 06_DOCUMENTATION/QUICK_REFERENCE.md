# 🚀 QUICK REFERENCE - E-Commerce Django Project

## 📌 One-Minute Setup

```bash
# Windows
setup.bat

# Linux/Mac
bash setup.sh
```

Then: `python manage.py runserver`

---

## 🌐 Main URLs

| Page | URL |
|------|-----|
| Home | `/` |
| Products | `/products/` |
| Cart | `/cart/` |
| Register | `/users/register/` |
| Login | `/users/login/` |
| Profile | `/users/profile/` |
| Checkout | `/orders/checkout/` |
| My Orders | `/orders/my-orders/` |
| Admin | `/admin/` |

---

## 👨‍💻 Developer Commands

```bash
# Create new app
python manage.py startapp appname

# Create migrations
python manage.py makemigrations

# Run migrations
python manage.py migrate

# Create superuser
python manage.py createsuperuser

# Django shell
python manage.py shell

# Collect static
python manage.py collectstatic

# Run tests
python manage.py test
```

---

## 📁 File Structure Quick Map

```
ecommerce/
├── users/          → Auth (register/login/profile)
├── catalog/        → Products (browse/search)
├── cart/           → Shopping (add/remove items)
├── orders/         → Checkout (shipping/orders)
├── payments/       → Payments (payment gateway)
├── core/           → Settings (configuration)
├── templates/      → HTML files
├── static/         → CSS/JS/Images
└── manage.py       → Django manager
```

---

## 🔐 Admin Panel

**URL**: `http://127.0.0.1:8000/admin/`

**Sections**:
- ✅ Users (manage accounts)
- ✅ Products (add/edit products)
- ✅ Categories (manage categories)
- ✅ Orders (view orders)
- ✅ Payments (track payments)

---

## 🛒 Shopping Workflow

1. Home → Browse/Search
2. Product Detail → Add to Cart
3. View Cart → Checkout
4. Enter Shipping → Select Payment
5. Confirm Order → Success Page
6. View in Profile → Order History

---

## 🔍 Key Files to Know

| File | Purpose |
|------|---------|
| `core/settings.py` | Project configuration |
| `core/urls.py` | Main URL routing |
| `users/models.py` | User model |
| `catalog/models.py` | Product model |
| `cart/cart.py` | Cart logic |
| `orders/models.py` | Order model |
| `payments/models.py` | Payment model |
| `requirements.txt` | Dependencies |

---

## 🐛 Common Issues & Fixes

**Port 8000 already in use?**
```bash
python manage.py runserver 8001
```

**Static files not showing?**
```bash
python manage.py collectstatic
```

**Database errors?**
```bash
python manage.py migrate --run-syncdb
```

---

## 📦 Technologies Used

- **Framework**: Django 4.2
- **Database**: SQLite (PostgreSQL for production)
- **Styling**: Bootstrap 5
- **Forms**: Django Crispy Forms
- **Storage**: Local file system

---

## 🎯 API Endpoints

### Users
- `POST /users/register/` - Register
- `POST /users/login/` - Login
- `GET /users/profile/` - View profile
- `POST /users/logout/` - Logout

### Products
- `GET /products/` - List products
- `GET /product/<slug>/` - Product detail

### Cart
- `GET /cart/` - View cart
- `POST /cart/add/<id>/` - Add to cart
- `POST /cart/remove/<id>/` - Remove from cart
- `POST /cart/update/<id>/` - Update quantity

### Orders
- `POST /orders/checkout/` - Checkout
- `GET /orders/success/<id>/` - Success
- `GET /orders/my-orders/` - Order history
- `GET /orders/detail/<id>/` - Order detail

### Payments
- `GET /payment/<order_id>/` - Payment page

---

## 🔧 Configuration Tips

### Enable Debug (Development)
Edit `core/settings.py`:
```python
DEBUG = True  # Set to False in production
```

### Add New App
```bash
python manage.py startapp myapp
```

Then add to `INSTALLED_APPS` in `settings.py`.

### Custom Settings
Create `.env` file (see `.env.example`):
```
SECRET_KEY=your-secret-key
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1

# Email OTP — Gmail SMTP (smtp.gmail.com:587, TLS)
GMAIL_EMAIL=your-email@gmail.com
GMAIL_APP_PASSWORD=abcd efgh ijkl mnop
```

Test email delivery: `python manage.py test_email you@example.com`

---

## 📊 Database Models

```
User
├── email
├── password
├── phone
├── address
└── city

Product
├── name
├── price
├── category
└── stock

Order
├── user
├── items[]
├── total
└── status

Payment
├── order
├── amount
├── method
└── status
```

---

## ✅ Checklist Before Production

- [ ] Set DEBUG = False
- [ ] Change SECRET_KEY
- [ ] Set ALLOWED_HOSTS
- [ ] Use PostgreSQL
- [ ] Configure email
- [ ] Set up HTTPS
- [ ] Use environment variables
- [ ] Integrate payment gateway
- [ ] Set up logging
- [ ] Configure static files CDN

---

## 📞 Useful Links

- Django Docs: https://docs.djangoproject.com
- Bootstrap: https://getbootstrap.com
- Stripe: https://stripe.com/docs
- Razorpay: https://razorpay.com/docs

---

## 🎓 Learning Path

1. Run the project
2. Browse as customer
3. Create products in admin
4. Place a test order
5. Check order in admin
6. Read the code
7. Modify & extend

---

**Ready to go? Start with:** `python manage.py runserver`
