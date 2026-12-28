#!/bin/bash
set -eu
cd "$(dirname "$0")"
python -m pip install -r ../requirements.txt
python manage.py migrate
echo "Create your own administrator with python manage.py createsuperuser"
echo "Run python manage.py runserver and open http://127.0.0.1:8000/"
