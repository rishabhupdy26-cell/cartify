from django.contrib.auth import get_user_model
User = get_user_model()

# Check if admin already exists
if not User.objects.filter(username='admin').exists():
    User.objects.create_superuser('admin', 'admin@shop.com', 'admin123')
    print("✅ Superuser 'admin' created successfully!")
    print("Username: admin")
    print("Email: admin@shop.com")
    print("Password: admin123")
else:
    print("⚠️ Superuser 'admin' already exists")
