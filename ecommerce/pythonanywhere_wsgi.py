"""
PythonAnywhere WSGI configuration for Cartify.

HOW TO USE:
Copy the contents of this file into the WSGI configuration file that
PythonAnywhere creates for your web app.  The path is usually:
  /var/www/<YOUR_PA_USERNAME>_pythonanywhere_com_wsgi.py

Replace <YOUR_PA_USERNAME> with your actual PythonAnywhere username
everywhere you see it below.
"""

import os
import sys

# ── 1. Add your project directory to the Python path ──────────────────
project_home = '/home/<YOUR_PA_USERNAME>/cartify/ecommerce'
if project_home not in sys.path:
    sys.path.insert(0, project_home)

# ── 2. Set environment variables BEFORE Django loads ──────────────────
os.environ['DJANGO_SETTINGS_MODULE'] = 'core.settings'
os.environ['DJANGO_PRODUCTION'] = '1'
os.environ['DJANGO_SECRET_KEY'] = '<PASTE_YOUR_SECRET_KEY_HERE>'

# Email OTP — Gmail SMTP (required for OTP login)
os.environ['GMAIL_EMAIL'] = '<your-email@gmail.com>'
os.environ['GMAIL_APP_PASSWORD'] = '<16-char Google App Password>'

# ── 3. Activate your virtualenv (PythonAnywhere sets this in the UI,
#       but adding it here is a safety net) ────────────────────────────
# Uncomment and edit the line below if static files don't load:
# activate_this = '/home/<YOUR_PA_USERNAME>/.virtualenvs/cartify-venv/bin/activate_this.py'
# exec(open(activate_this).read(), {'__file__': activate_this})

# ── 4. Start the WSGI application ────────────────────────────────────
from django.core.wsgi import get_wsgi_application
application = get_wsgi_application()
