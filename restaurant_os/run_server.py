"""
Entry point for the standalone macOS app.
PyInstaller bundles this into a single binary.
Runs Django with waitress (pure-Python WSGI server).
"""
import os
import sys
import logging

logging.basicConfig(level=logging.INFO, format='[Django] %(message)s')
log = logging.getLogger(__name__)

# ── Path fix for PyInstaller ──────────────────────────────────────────────────
if getattr(sys, 'frozen', False):
    bundle_dir = os.path.dirname(sys.executable)
    sys.path.insert(0, bundle_dir)
    sys.path.insert(0, sys._MEIPASS)
else:
    bundle_dir = os.path.dirname(os.path.abspath(__file__))

os.chdir(bundle_dir)

# ── Django setup ──────────────────────────────────────────────────────────────
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.standalone')

import django
django.setup()

# ── Run migrations (safe to run every time — skips if already applied) ────────
log.info("Checking database migrations...")
from django.core.management import call_command
try:
    call_command('migrate', '--run-syncdb', verbosity=0)
    log.info("Migrations up to date.")
except Exception as e:
    log.warning(f"Migration warning (non-fatal): {e}")

# ── Verify existing data is accessible ───────────────────────────────────────
try:
    from apps.accounts.models import User, Branch
    user_count   = User.objects.count()
    branch_count = Branch.objects.count()
    owner        = User.objects.filter(role='OWNER').first()

    log.info(f"Database connected ✓")
    log.info(f"  Users: {user_count}  |  Branches: {branch_count}")

    if owner:
        log.info(f"  Owner account: {owner.email}")
    else:
        # Only create a default owner if none exists at all
        log.warning("No OWNER account found — creating default...")
        User.objects.create_superuser(
            email='owner@restaurant.com',
            password='owner123',
            full_name='Owner',
            role='OWNER',
        )
        log.info("Default owner created: owner@restaurant.com / owner123")
        log.info("IMPORTANT: Change this password immediately after login!")

except Exception as e:
    log.error(f"Database check failed: {e}")
    log.error("Make sure PostgreSQL is running and credentials in standalone.py are correct.")
    sys.exit(1)

# ── Start waitress server ─────────────────────────────────────────────────────
from django.core.wsgi import get_wsgi_application
application = get_wsgi_application()

port = int(os.environ.get('DJANGO_PORT', '8000'))
log.info(f"Starting server on http://127.0.0.1:{port}")

from waitress import serve
serve(application, host='127.0.0.1', port=port, threads=8)