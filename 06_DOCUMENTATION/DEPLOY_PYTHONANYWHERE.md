# Cartify — PythonAnywhere Deployment Guide

Everything in the code is **already prepared**. You just need to perform
these manual steps on PythonAnywhere because they require your account.

---

## STEP 1 — Create a PythonAnywhere Account

1. Go to **https://www.pythonanywhere.com** and sign up for a **free** account.
2. Your username becomes part of your URL: `https://<username>.pythonanywhere.com`
3. **Remember your username** — you need it in several places below.

---

## STEP 2 — Upload the Project

### Option A: Upload as ZIP (Simplest)

1. On your PC, **ZIP** the entire `ecommerce shopdjango` folder.
2. On PythonAnywhere, go to **Files** tab.
3. Navigate to `/home/<username>/`
4. Click **Upload a file** and upload the ZIP.
5. Open a **Bash console** (Consoles tab → Bash) and run:

```bash
cd ~
unzip "ecommerce shopdjango.zip" -d cartify_temp
mv cartify_temp/ecommerce\ shopdjango/* cartify/ 2>/dev/null || mv cartify_temp/* cartify/
rm -rf cartify_temp *.zip
```

### Option B: Git Clone (If pushed to GitHub)

```bash
cd ~
git clone https://github.com/<your-github-username>/<your-repo>.git cartify
```

Verify the structure:
```bash
ls ~/cartify/ecommerce/manage.py
```

---

## STEP 3 — Create a Virtual Environment

```bash
mkvirtualenv cartify-venv --python=/usr/bin/python3.10
```

---

## STEP 4 — Install Dependencies

```bash
workon cartify-venv
cd ~/cartify
pip install -r requirements.txt
```

---

## STEP 5 — Generate a Secret Key

```bash
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

**Copy the output** — you will paste it in Step 8c.

---

## STEP 6 — Edit settings.py — Replace Placeholder

```bash
cd ~/cartify/ecommerce/core
nano settings.py
```

Replace every `<YOUR_PA_USERNAME>` with your actual PythonAnywhere username.
There are 3 occurrences in `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`.

Save: `Ctrl+O`, Enter, `Ctrl+X`.

---

## STEP 7 — Create a Web App

1. Go to PythonAnywhere **Web** tab.
2. Click **Add a new web app** → Next.
3. Select **Manual configuration** (NOT "Django").
4. Select **Python 3.10**.
5. Click Next.

---

## STEP 8 — Configure the Web App

### 8a. Virtualenv path

On the Web tab, in the **Virtualenv** section, enter:
```
/home/<username>/.virtualenvs/cartify-venv
```

### 8b. Source code directory

In the **Code** section, set Source code to:
```
/home/<username>/cartify/ecommerce
```

### 8c. WSGI file

Click the **WSGI configuration file** link. **Delete everything** and paste:

```python
import os
import sys

project_home = '/home/<username>/cartify/ecommerce'
if project_home not in sys.path:
    sys.path.insert(0, project_home)

os.environ['DJANGO_SETTINGS_MODULE'] = 'core.settings'
os.environ['DJANGO_PRODUCTION'] = '1'
os.environ['DJANGO_SECRET_KEY'] = '<PASTE_SECRET_KEY_FROM_STEP_5>'

# Email OTP — Gmail SMTP (required for OTP login)
os.environ['GMAIL_EMAIL'] = 'your-email@gmail.com'
os.environ['GMAIL_APP_PASSWORD'] = 'abcd efgh ijkl mnop'  # 16-char Google App Password

from django.core.wsgi import get_wsgi_application
application = get_wsgi_application()
```

Replace `<username>` and `<PASTE_SECRET_KEY_FROM_STEP_5>` with real values. Save.

### 8d. Static files mapping

On the Web tab, in **Static files**, add:

| URL | Directory |
|-----|-----------|
| `/static/` | `/home/<username>/cartify/ecommerce/staticfiles` |
| `/media/` | `/home/<username>/cartify/ecommerce/media` |

---

## STEP 9 — Migrate & Collect Static

```bash
workon cartify-venv
cd ~/cartify/ecommerce
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py seed_products
python manage.py seed_gamification
```

---

## STEP 10 — Create a Superuser

```bash
python manage.py createsuperuser
```

---

## STEP 11 — Reload & Visit

1. Go to the **Web** tab.
2. Click the green **Reload** button.
3. Visit: **https://\<username\>.pythonanywhere.com**
4. Admin: **https://\<username\>.pythonanywhere.com/admin/**

---

## Troubleshooting

| Problem | Fix |
|---------|-----|
| "Something went wrong" | Web tab → Error log. Usually a path typo in the WSGI file. |
| Static files not loading | Verify `/static/` mapping points to `.../staticfiles` (not `.../static`). Re-run collectstatic. Reload. |
| Images not showing | Verify `/media/` mapping. Make sure `media/` folder was uploaded. |
| CSRF error on forms | Ensure username in `CSRF_TRUSTED_ORIGINS` in settings.py is correct. |
| DisallowedHost error | Ensure username in `ALLOWED_HOSTS` in settings.py is correct. |

## Quick Reference

| Item | Value |
|------|-------|
| Settings module | `core.settings` |
| Project root | `~/cartify/ecommerce/` |
| manage.py | `~/cartify/ecommerce/manage.py` |
| Static collected | `~/cartify/ecommerce/staticfiles/` |
| Media files | `~/cartify/ecommerce/media/` |
| Database | `~/cartify/ecommerce/db.sqlite3` |
| Virtual env | `~/.virtualenvs/cartify-venv/` |
| Your live URL | `https://<username>.pythonanywhere.com` |
