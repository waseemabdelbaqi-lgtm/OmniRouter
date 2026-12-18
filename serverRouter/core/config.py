"""Shared configuration constants for the OmniLLM API."""
import base64
import json
import os
import firebase_admin
from firebase_admin import credentials, firestore

def load_firebase_credentials():
    """Service-account key from FIREBASE_CREDENTIALS_JSON (raw or base64 JSON), else from a key file.

    The env var suits hosts without secret files; never commit the key (see firebase-credentials.example.json).
    """
    raw = os.getenv("FIREBASE_CREDENTIALS_JSON", "").strip()
    if raw:
        if not raw.startswith("{"):
            raw = base64.b64decode(raw).decode("utf-8")
        info = json.loads(raw)
        if not isinstance(info, dict):
            # Never echo the value: it may hold the private key
            raise ValueError("FIREBASE_CREDENTIALS_JSON must be a service-account JSON object (raw or base64)")
        return credentials.Certificate(info)
    return credentials.Certificate(os.getenv("FIREBASE_CREDENTIALS_PATH", "firebase-credentials.json"))

cred = load_firebase_credentials()
app = firebase_admin.initialize_app(cred)
db = firestore.client()
VALID_API_KEYS = set()

def update_api_keys(keys_snapshot, changes, read_time):
    """Update the VALID_API_KEYS set when changes occur in Firestore."""
    global VALID_API_KEYS
    VALID_API_KEYS = {key.id for key in keys_snapshot}

initial_keys = db.collection('api_keys').get()
update_api_keys(initial_keys, None, None)
api_keys_watch = db.collection('api_keys').on_snapshot(update_api_keys)

PROVIDERS = {}
# Per-user lifetime token limit; Claude Code sessions need far more than the default
MAX_TOKENS = int(os.getenv("OMNI_MAX_TOKENS", "100000"))

# Upstream for the /v1/messages pass-through. Deliberately not ANTHROPIC_BASE_URL,
# which clients set to point at OmniRouter itself.
ANTHROPIC_UPSTREAM_URL = os.getenv("OMNI_ANTHROPIC_UPSTREAM_URL", "https://api.anthropic.com").rstrip("/")
