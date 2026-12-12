# Configuration

[Cartify file guide](../CARTIFY_FILE_GUIDE.md)

- [ecommerce/core/settings.py](../ecommerce/core/settings.py). Installed apps, database, templates, static and media paths, and environment loading
- [ecommerce/core/urls.py](../ecommerce/core/urls.py). Main URL routes
- [ecommerce/core/wsgi.py](../ecommerce/core/wsgi.py). WSGI application entry point
- [ecommerce/core/asgi.py](../ecommerce/core/asgi.py). ASGI application entry point
- [ecommerce/pythonanywhere_wsgi.py](../ecommerce/pythonanywhere_wsgi.py). PythonAnywhere WSGI configuration
- [requirements.txt](../requirements.txt). Python dependencies
- [.env.example](../.env.example). Example environment configuration
- [.gitignore](../.gitignore). Ignore rules for local configuration and generated files
- [setup.bat](../setup.bat). Windows setup script
- [setup.sh](../setup.sh). Shell setup script at the workspace root
- [ecommerce/setup.sh](../ecommerce/setup.sh). Existing Django-root shell setup script
- [.vscode/settings.json](../.vscode/settings.json). Workspace Explorer settings
- [06_DOCUMENTATION/DEPLOY_PYTHONANYWHERE.md](../06_DOCUMENTATION/DEPLOY_PYTHONANYWHERE.md). Deployment instructions

Django loads environment files from the Django root and workspace root when
present. Keep the local environment files private and use the example when
sharing configuration instructions.
