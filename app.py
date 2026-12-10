"""Vercel entry point for the public CareAxiom workspace."""

import os
import sys
from pathlib import Path

os.environ.setdefault("MEDICAL_DESERT_ENVIRONMENT", "public-demo")
os.environ.setdefault("MEDICAL_DESERT_IDENTITY_MODE", "public_demo")
os.environ.setdefault("MEDICAL_DESERT_DATABASE_PATH", "/tmp/careaxiom/public-demo.db")
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from medical_desert.api.main import app  # noqa: E402
