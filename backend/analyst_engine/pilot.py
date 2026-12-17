"""Single-user local pilot entry point; deployment does not imply public readiness."""

import os
from .api import create_app


def create_pilot_app():
    if os.getenv("RENDER") or os.getenv("BOBI_HOSTED"):
        from .hosted import create_hosted_app
        return create_hosted_app()
    return create_app(os.environ.get("ANALYST_DATA_DIR", "data"))
