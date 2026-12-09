"""
MediNear AI — Shared Flask Extensions (extensions.py)
Centralizes CSRF, Rate Limiter, Migrate, and SocketIO instances cleanly.
"""

import os
from flask_wtf.csrf import CSRFProtect
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_migrate import Migrate
from flask_socketio import SocketIO

csrf = CSRFProtect()
limiter = Limiter(
    key_func=get_remote_address,
    storage_uri=os.environ.get("RATELIMIT_STORAGE_URI", "memory://"),
    default_limits=[],
)
migrate = Migrate()
socketio = SocketIO(async_mode="threading")
