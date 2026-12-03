import os
import unittest
from unittest.mock import patch

from shipsense_api.main import create_app


class RuntimeSettingsTests(unittest.TestCase):
    def test_unsupported_profile_does_not_echo_value(self):
        with patch.dict(os.environ, {"SHIPSENSE_PROFILE": "secret-example"}):
            with self.assertRaisesRegex(RuntimeError, r"^SHIPSENSE_PROFILE must be local\.$"):
                create_app()
