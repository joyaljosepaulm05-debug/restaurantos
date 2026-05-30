from .base import *

DEBUG = True

DATABASES['default']['NAME'] = config('DB_NAME', default='restaurant_os_dev')