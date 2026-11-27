"""Single-user local pilot entry point; deployment does not imply public readiness."""

import os
from .api import create_app


def create_pilot_app():
    return create_app(os.environ.get("ANALYST_DATA_DIR", "data"))
