# -*- mode: python ; coding: utf-8 -*-
import os
import sys
from PyInstaller.utils.hooks import collect_all, collect_data_files

block_cipher = None

# Collect Django and all apps
datas = []
hiddenimports = []

# Core Django
django_data, django_bins, django_hidden = collect_all('django')
datas     += django_data
hiddenimports += django_hidden

# DRF
drf_data, _, drf_hidden = collect_all('rest_framework')
datas         += drf_data
hiddenimports += drf_hidden

# JWT
jwt_data, _, jwt_hidden = collect_all('rest_framework_simplejwt')
datas         += jwt_data
hiddenimports += jwt_hidden

# CORS
cors_data, _, cors_hidden = collect_all('corsheaders')
datas         += cors_data
hiddenimports += cors_hidden

# decouple
datas += collect_data_files('decouple')

# Your app source files — include everything
datas += [
    ('apps',     'apps'),
    ('config',   'config'),
    ('services', 'services'),
]

a = Analysis(
    ['run_server.py'],
    pathex=['.'],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports + [
        'apps.accounts',
        'apps.accounts.models',
        'apps.accounts.views',
        'apps.accounts.serializers',
        'apps.accounts.urls',
        'apps.accounts.permissions',
        'apps.accounts.exceptions',
        'apps.inventory',
        'apps.inventory.models',
        'apps.inventory.views',
        'apps.inventory.serializers',
        'apps.inventory.urls',
        'apps.inventory.signals',
        'apps.billing',
        'apps.billing.models',
        'apps.billing.views',
        'apps.billing.serializers',
        'apps.billing.urls',
        'apps.members',
        'apps.members.models',
        'apps.members.views',
        'apps.members.serializers',
        'apps.members.urls',
        'apps.attendance',
        'apps.attendance.models',
        'apps.attendance.views',
        'apps.attendance.serializers',
        'apps.attendance.urls',
        'apps.analytics',
        'apps.analytics.views',
        'apps.analytics.urls',
        'apps.admin_panel',
        'apps.admin_panel.models',
        'apps.admin_panel.views',
        'apps.admin_panel.serializers',
        'apps.admin_panel.urls',
        'services.inventory_service',
        'services.sales_service',
        'services.credit_service',
        'services.attendance_service',
        'services.receipt_service',
        'services.analytics_service',
        'django.contrib.admin',
        'django.contrib.auth',
        'django.contrib.contenttypes',
        'django.contrib.sessions',
        'django.contrib.staticfiles',
        'django.db.backends.sqlite3',
        'waitress',
        'waitress.server',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['face_recognition', 'dlib'],   # exclude heavy optional libs
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='django_server',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,   # no terminal window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='django_server',
)