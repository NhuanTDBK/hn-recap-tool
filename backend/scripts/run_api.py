#!/usr/bin/env python3
"""Run the HN Pal app API locally: ``python backend/scripts/run_api.py``."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import uvicorn

from app.infrastructure.config.settings import settings

if __name__ == "__main__":
    uvicorn.run("app.main:app", host=settings.api_host, port=settings.api_port)
