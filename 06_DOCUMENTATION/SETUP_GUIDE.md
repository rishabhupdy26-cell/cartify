# E-Commerce Django Project - Setup & Installation Guide

This is a complete Django e-commerce application with product catalog, shopping cart, orders, and payment processing.

## ✅ Project Features

- **Product Catalog**: Browse products by category, search functionality
- **User Management**: Registration, login, profile management  
- **Shopping Cart**: Add/remove items, manage quantities (session-based)
- **Orders**: Checkout process, order history, order tracking
- **Payments**: Multiple payment methods (COD, Card, UPI, Wallet)
- **Admin Dashboard**: Full Django admin interface for managing products, orders, users
- **Responsive Design**: Bootstrap 5 styling included

## 📋 Prerequisites

- Python 3.8+
- pip (Python package manager)

## 🚀 Installation & Setup

### Step 1: Install Dependencies

```bash
pip install -r requirements.txt
```

### Step 2: Database Setup

Run migrations to create database tables:

```bash
python manage.py makemigrations
python manage.py migrate
```

### Step 3: Create Superuser (Admin)

```bash
python manage.py createsuperuser
```

Then follow the prompts to create an admin account.

### Step 4: Collect Static Files (Optional, for production)

```bash
python manage.py collectstatic
```

### Step 5: Run Development Server

```bash
python manage.py runserver
```

The application will be available at: **http://127.0.0.1:8000/**

## 📁 Project Structure

```
ecommerce/
├── catalog/          # Product catalog & categories
├── cart/             # Shopping cart (session-based)
├── users/            # User authentication & profiles
├── orders/           # Order management
├── payments/         # Payment processing
├── core/             # Project settings & URLs
├── templates/        # HTML templates
├── static/           # CSS, JavaScript, Images
├── db.sqlite3        # SQLite database
└── manage.py         # Django management script
```

## 🔑 Key URLs

| URL | Purpose |
|-----|---------|
| `/` | Home page with featured products |
| `/admin/` | Django admin panel |
| `/products/` | Product listing & search |
| `/product/<slug>/` | Product detail page |
| `/users/register/` | User registration |
| `/users/login/` | User login |
| `/users/profile/` | User profile & order history |
| `/cart/` | Shopping cart view |
| `/orders/checkout/` | Checkout page |
| `/orders/my-orders/` | Order history |

## 👤 Admin Panel

1. Go to: **http://127.0.0.1:8000/admin/**
2. Login with superuser credentials
3. Manage:
   - Products & Categories
   - Orders & Order Items
   - Payments
   - Users

## 🛒 Usage Examples

### Adding Products (via Admin)
1. Login to admin panel
2. Go to **Catalog → Products**
3. Click **Add Product**
4. Fill in product details and save

### Making a Purchase
1. Browse products on home page
2. Click "Add to Cart"
3. View cart at `/cart/`
4. Click "Proceed to Checkout"
5. Fill shipping details
6. Select payment method
7. Complete payment

## 🔧 Configuration

### Important Settings (core/settings.py)

- **DEBUG = True** (Set to False in production)
- **ALLOWED_HOSTS = ['*']** (Specify domains in production)
- **SECRET_KEY** (Generate new key for production)
- **DATABASE** (Currently SQLite, switch to PostgreSQL for production)
- **MEDIA_ROOT** (Where uploaded images are stored)

### Session Configuration
- Cart data stored in Django sessions
- Default session age: 24 hours

## 🎨 Customization

### Add to Template Context
Edit `cart/context_processors.py` to add more variables to all templates.

### Styling
- Bootstrap 5 is included
- CSS files in `static/css/`
- Override in `templates/`

### Payment Methods
Edit `PAYMENT_METHOD_CHOICES` in `payments/models.py` to add new methods.

## 🐛 Troubleshooting

### Migration Errors
```bash
python manage.py makemigrations --empty users
python manage.py migrate
```

### Static Files Not Loading
```bash
python manage.py collectstatic --noinput
```

### Database Issues
```bash
# Backup current DB
cp db.sqlite3 db.sqlite3.bak

# Delete and recreate
rm db.sqlite3
python manage.py migrate
python manage.py createsuperuser
```

## 📦 Dependencies

See `requirements.txt` for full list:
- Django 4.2.0
- Pillow (image handling)
- django-crispy-forms (form rendering)
- crispy-bootstrap5 (Bootstrap 5 support)
- stripe (optional, for Stripe payments)

## 🔒 Security Notes

⚠️ **For Development Only** - Before production deployment:

1. Change `SECRET_KEY` to a unique value
2. Set `DEBUG = False`
3. Set specific `ALLOWED_HOSTS`
4. Use PostgreSQL instead of SQLite
5. Set up HTTPS
6. Configure email backend for notifications
7. Add proper payment gateway integration
8. Implement rate limiting
9. Set up CORS if needed

## 📝 Database Models

### User Model
- Custom user with email as username
- Fields: phone, address, city, state, pincode

### Product Model
- Name, description, price, stock
- Category relationships
- Featured/active status
- Discount calculation

### Order Model
- User reference, shipping details
- Payment method & status
- Order items tracking

### Payment Model
- Order reference
- Amount, method, status
- Transaction ID
- Payment gateway response

## ✨ Next Steps

1. ✅ Run the project successfully
2. Create some test products in admin
3. Test user registration & login
4. Test adding products to cart
5. Complete a test order
6. Integrate real payment gateway (Stripe/Razorpay)
7. Add email notifications
8. Deploy to production

## 📞 Support

For issues or questions, check:
- Django documentation: https://docs.djangoproject.com
- Project README files in each app directory
- Django error messages and traceback

---

**Project Version**: 1.0.0  
**Status**: Ready for development and testing
