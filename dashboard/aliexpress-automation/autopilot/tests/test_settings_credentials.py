import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from autopilot import settings


class FakeKeyring:
    def __init__(self):
        self.values = {}

    def get_password(self, service, username):
        return self.values.get((service, username))

    def set_password(self, service, username, password):
        self.values[(service, username)] = password


class CredentialManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.secrets_file = root / "autopilot_secrets.json"
        self.legacy_file = root / "settings.json"
        self.keyring = FakeKeyring()
        self.windows_patch = patch.object(settings, "IS_WINDOWS", True)
        self.keyring_patch = patch.object(settings, "_windows_keyring", return_value=self.keyring)
        self.env_patch = patch.dict("os.environ", {}, clear=True)
        self.windows_patch.start()
        self.keyring_patch.start()
        self.env_patch.start()
        self.secrets_path_patch = patch.object(settings, "SECRETS_FILE", self.secrets_file)
        self.legacy_path_patch = patch.object(settings, "LEGACY_SETTINGS", self.legacy_file)
        self.secrets_path_patch.start()
        self.legacy_path_patch.start()

    def tearDown(self):
        self.legacy_path_patch.stop()
        self.secrets_path_patch.stop()
        self.env_patch.stop()
        self.keyring_patch.stop()
        self.windows_patch.stop()
        self.temp_dir.cleanup()

    def test_saving_token_uses_credential_manager_and_removes_plaintext(self):
        self.legacy_file.write_text(json.dumps({"telegram_bot_token": "old-token", "telegram_channel_id": "@shop"}))

        settings.set_secrets({"telegram_bot_token": "new-token"})

        self.assertEqual(self.keyring.get_password(settings.WINDOWS_CREDENTIAL_SERVICE, "telegram_bot_token"), "new-token")
        self.assertNotIn("telegram_bot_token", json.loads(self.legacy_file.read_text()))
        self.assertNotIn("telegram_bot_token", json.loads(self.secrets_file.read_text()))
        self.assertEqual(settings.secret("telegram_bot_token"), "new-token")

    def test_legacy_token_is_migrated_on_first_read(self):
        self.legacy_file.write_text(json.dumps({"telegram_bot_token": "legacy-token", "telegram_channel_id": "@shop"}))

        self.assertEqual(settings.secret("telegram_bot_token"), "legacy-token")
        self.assertEqual(self.keyring.get_password(settings.WINDOWS_CREDENTIAL_SERVICE, "telegram_bot_token"), "legacy-token")
        self.assertNotIn("telegram_bot_token", json.loads(self.legacy_file.read_text()))

    def test_environment_token_takes_precedence(self):
        with patch.dict("os.environ", {"AP_TELEGRAM_BOT_TOKEN": "env-token"}):
            self.assertEqual(settings.secret("telegram_bot_token"), "env-token")
        self.assertIsNone(self.keyring.get_password(settings.WINDOWS_CREDENTIAL_SERVICE, "telegram_bot_token"))

    def test_aliexpress_credentials_are_kept_in_credential_manager(self):
        values = {"aliexpress_app_key": "key-1", "aliexpress_app_secret": "secret-1", "aliexpress_tracking_id": "track-1"}
        self.secrets_file.write_text(json.dumps({"aliexpress_app_key": "old-key"}))

        settings.set_secrets(values)

        for name, value in values.items():
            self.assertEqual(self.keyring.get_password(settings.WINDOWS_CREDENTIAL_SERVICE, name), value)
            self.assertEqual(settings.secret(name), value)
        self.assertEqual(json.loads(self.secrets_file.read_text()), {})


if __name__ == "__main__":
    unittest.main()
