import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("TF_ENABLE_ONEDNN_OPTS", "0")

application = get_wsgi_application()

