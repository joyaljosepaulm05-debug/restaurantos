from .base import *
import os
import sys

DEBUG = False

# When running as a PyInstaller bundle, find the correct data path
if getattr(sys, 'frozen', False):
    # Running inside PyInstaller bundle
    BUNDLE_DIR = os.path.dirname(sys.executable)
else:
    BUNDLE_DIR = BASE_DIR

# SQLite — no PostgreSQL needed for standalone
DATABASES = {
    'default': {
        'ENGINE':   'django.db.backends.postgresql',
        'NAME':     'restaurant_os_dev',      # your existing DB name
        'USER':     'postgres',
        'PASSWORD': ' ',
        'HOST':     'localhost',
        'PORT':     '5432',
    }
}

# Static files
STATIC_ROOT = os.path.join(BUNDLE_DIR, 'static')
STATIC_URL  = '/static/'

# Security
SECRET_KEY   = 'standalone-secret-change-in-production-build'
ALLOWED_HOSTS = ['127.0.0.1', 'localhost']

# Disable HTTPS-only features for local app
SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False

# CORS — allow Next.js on 3000
CORS_ALLOWED_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]
CORS_ALLOW_ALL_ORIGINS = True