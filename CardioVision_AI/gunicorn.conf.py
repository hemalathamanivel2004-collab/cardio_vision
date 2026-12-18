"""Gunicorn settings (Render-compatible). Torch models are memory-heavy: keep 1 worker, use threads."""
import os

bind = f"0.0.0.0:{os.getenv('PORT', '10000')}"
workers = int(os.getenv("WEB_CONCURRENCY", "1"))
threads = int(os.getenv("GUNICORN_THREADS", "2"))
timeout = int(os.getenv("GUNICORN_TIMEOUT", "900"))   # long CT inference requests
graceful_timeout = 60
accesslog = "-"
errorlog = "-"
loglevel = os.getenv("LOG_LEVEL", "info")
