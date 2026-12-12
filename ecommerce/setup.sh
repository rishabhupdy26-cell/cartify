#!/bin/bash
echo "Setting up ShopDjango..."
pip install django pillow
python manage.py migrate
python manage.py shell -c "
from django.contrib.auth import get_user_model
User = get_user_model()
if not User.objects.filter(email='admin@shop.com').exists():
    User.objects.create_superuser('admin', 'admin@shop.com', 'admin123')
    print('Admin created: admin@shop.com / admin123')
else:
    print('Admin already exists')
"
echo ""
echo "✅ Setup complete!"
echo "Run: python manage.py runserver"
echo "Open: http://127.0.0.1:8000"
echo "Admin: http://127.0.0.1:8000/admin/ (admin@shop.com / admin123)"
