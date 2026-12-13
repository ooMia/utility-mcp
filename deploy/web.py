"""Serve the built UI and API on the same origin."""

from backend.main import app
from fastapi.staticfiles import StaticFiles

app.mount("/", StaticFiles(directory="/app/dist", html=True))
