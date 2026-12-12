@echo off
REM Quick setup script for the e-commerce Django project (Windows)

echo.
echo 🚀 E-Commerce Django Project - Auto Setup (Windows)
echo =================================================
echo.

REM Check Python
echo Checking Python installation...
python --version
if errorlevel 1 (
    echo ERROR: Python is not installed or not in PATH
    pause
    exit /b 1
)

REM Install dependencies
echo.
echo Installing required packages...
pip install -r requirements.txt
if errorlevel 1 (
    echo ERROR: Failed to install dependencies
    pause
    exit /b 1
)

REM Create migrations
echo.
echo Creating database migrations...
python manage.py makemigrations
if errorlevel 1 (
    echo ERROR: Failed to create migrations
    pause
    exit /b 1
)

REM Run migrations
echo.
echo Running migrations...
python manage.py migrate
if errorlevel 1 (
    echo ERROR: Failed to run migrations
    pause
    exit /b 1
)

REM Create superuser
echo.
echo Creating superuser account...
echo Follow the prompts to set up your admin account:
python manage.py createsuperuser
if errorlevel 1 (
    echo ERROR: Failed to create superuser
    pause
    exit /b 1
)

REM Collect static files
echo.
echo Collecting static files...
python manage.py collectstatic --noinput
if errorlevel 1 (
    echo WARNING: Some issues with static files, but continuing...
)

echo.
echo =================================================
echo ✅ Setup complete!
echo.
echo To start the development server, run:
echo   python manage.py runserver
echo.
echo Then visit: http://127.0.0.1:8000/
echo Admin panel: http://127.0.0.1:8000/admin/
echo.
pause
