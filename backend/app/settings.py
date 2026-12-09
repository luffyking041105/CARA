"""API settings from environment variables (never hard-code secrets; none are needed yet).

  CARA_CORS_ORIGINS    comma-separated origins allowed to call the API from a browser
                       (default: the Vite dev server on port 5173 and the CARA desktop app on port 5180)
  CARA_PRELOAD_MODELS  "1" (default) loads all models at start-up; "0" loads them on first use (faster start)
  CARA_MODELS_DIR      where trained models live (default: ml/models), read by cara_core
"""

from __future__ import annotations

import os

CORS_ORIGINS = [o.strip() for o in os.environ.get(
    "CARA_CORS_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5180,http://127.0.0.1:5180").split(",") if o.strip()]
PRELOAD_MODELS = os.environ.get("CARA_PRELOAD_MODELS", "1") == "1"
API_VERSION = "0.1.0"
