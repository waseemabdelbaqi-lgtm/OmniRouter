"""
Tests for loading the Firebase service-account key (serverRouter.core.config).

Runs offline: firebase_admin is stubbed, so no credentials are needed.
Run: python -m pytest testLib/test_config.py -v
"""
import base64
import json
import types

import pytest
from .test_messages import import_config_without_firebase

config = import_config_without_firebase()

SERVICE_ACCOUNT = {
    "type": "service_account",
    "project_id": "test-project",
    "private_key": "-----BEGIN PRIVATE KEY-----\nnot-a-real-key\n-----END PRIVATE KEY-----\n",
    "client_email": "test@test-project.iam.gserviceaccount.com",
}


class TestFirebaseCredentials:
    @pytest.fixture(autouse=True)
    def setup(self, monkeypatch):
        # Certificate echoes what it was given: a dict (from JSON) or a file path
        monkeypatch.setattr(config, "credentials", types.SimpleNamespace(Certificate=lambda source: source))
        monkeypatch.delenv("FIREBASE_CREDENTIALS_JSON", raising=False)
        monkeypatch.delenv("FIREBASE_CREDENTIALS_PATH", raising=False)
        self.monkeypatch = monkeypatch

    def test_defaults_to_key_file(self):
        assert config.load_firebase_credentials() == "firebase-credentials.json"

    def test_key_file_path_from_env(self):
        self.monkeypatch.setenv("FIREBASE_CREDENTIALS_PATH", "/etc/secrets/firebase.json")
        assert config.load_firebase_credentials() == "/etc/secrets/firebase.json"

    def test_raw_json_from_env(self):
        self.monkeypatch.setenv("FIREBASE_CREDENTIALS_JSON", json.dumps(SERVICE_ACCOUNT, indent=2))
        assert config.load_firebase_credentials() == SERVICE_ACCOUNT

    def test_base64_json_from_env(self):
        encoded = base64.b64encode(json.dumps(SERVICE_ACCOUNT).encode()).decode()
        self.monkeypatch.setenv("FIREBASE_CREDENTIALS_JSON", f"  {encoded}\n")
        assert config.load_firebase_credentials() == SERVICE_ACCOUNT

    def test_json_env_takes_precedence_over_path(self):
        self.monkeypatch.setenv("FIREBASE_CREDENTIALS_PATH", "/etc/secrets/firebase.json")
        self.monkeypatch.setenv("FIREBASE_CREDENTIALS_JSON", json.dumps(SERVICE_ACCOUNT))
        assert config.load_firebase_credentials() == SERVICE_ACCOUNT

    def test_invalid_json_fails_loudly(self):
        self.monkeypatch.setenv("FIREBASE_CREDENTIALS_JSON", "{not json")
        with pytest.raises(ValueError):
            config.load_firebase_credentials()

    def test_double_encoded_json_is_rejected_without_leaking_key(self):
        # A JSON string (not object) must not reach Certificate, which would treat it as a path
        encoded = base64.b64encode(json.dumps(json.dumps(SERVICE_ACCOUNT)).encode()).decode()
        self.monkeypatch.setenv("FIREBASE_CREDENTIALS_JSON", encoded)
        with pytest.raises(ValueError) as excinfo:
            config.load_firebase_credentials()
        assert "PRIVATE KEY" not in str(excinfo.value)

    def test_blank_env_falls_back_to_file(self):
        self.monkeypatch.setenv("FIREBASE_CREDENTIALS_JSON", "   ")
        assert config.load_firebase_credentials() == "firebase-credentials.json"
