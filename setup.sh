#!/bin/bash
# Quick setup script for the e-commerce Django project

echo "🚀 E-Commerce Django Project - Auto Setup"
echo "=========================================="

# Check Python
echo "✓ Checking Python installation..."
python --version

# Install dependencies
echo "✓ Installing required packages..."
pip install -r requirements.txt

# Create migrations
echo "✓ Creating database migrations..."
python manage.py makemigrations

# Run migrations
echo "✓ Running migrations..."
python manage.py migrate

# Create superuser prompt
echo ""
echo "✓ Creating superuser account..."
echo "Follow the prompts to set up your admin account:"
python manage.py createsuperuser

# Collect static files
echo "✓ Collecting static files..."
python manage.py collectstatic --noinput

echo ""
echo "=========================================="
echo "✅ Setup complete!"
echo ""
echo "To start the development server, run:"
echo "  python manage.py runserver"
echo ""
echo "Then visit: http://127.0.0.1:8000/"
echo "Admin panel: http://127.0.0.1:8000/admin/"
