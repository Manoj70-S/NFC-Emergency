# Gunicorn configuration file for Render deployment
import os

# Worker timeout in seconds. Increased from default 30s to 120s
# to prevent worker timeouts during ML model execution.
timeout = 120

# Single worker with 2 threads is ideal for 512MB RAM containers
workers = 1
threads = 2
keepalive = 5
bind = f"0.0.0.0:{os.environ.get('PORT', '8000')}"
