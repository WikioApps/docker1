import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "runtime", Path(__file__).resolve().parents[1] / "container/runtime.py"
)
runtime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runtime)


class RuntimeTests(unittest.TestCase):
    def env(self, **overrides):
        return dict(
            BOT_TOKEN="123456:TEST_ONLY_NOT_A_REAL_TOKEN", OWNER_ID="123456",
            TELEGRAM_API="123456", TELEGRAM_HASH="0" * 32, **overrides
        )

    def test_defaults(self):
        env = self.env()
        runtime.configure(env)
        self.assertEqual(env["PORT"], "8080")
        self.assertEqual(env["STREAM_PORT"], "8091")
        self.assertEqual(env["WZML_MAX_TRANSMISSIONS"], "2")

    def test_hosting_port_8091_moves_stream_service(self):
        env = self.env(PORT="8091")
        runtime.configure(env)
        self.assertEqual(env["STREAM_PORT"], "8092")

    def test_hosting_port_8081_moves_rclone_service(self):
        env = self.env(PORT="8081")
        runtime.configure(env)
        self.assertEqual(env["RCLONE_SERVE_PORT"], "8082")

    def test_custom_ports_and_transmission_limit(self):
        env = self.env(PORT="7860", STREAM_PORT="9091", WZML_MAX_TRANSMISSIONS="4")
        runtime.configure(env)
        self.assertEqual(env["PORT"], "7860")
        self.assertEqual(env["STREAM_PORT"], "9091")
        self.assertEqual(env["WZML_MAX_TRANSMISSIONS"], "4")

    def test_invalid_and_conflicting_ports(self):
        for values in (
            {"PORT": "bad"}, {"PORT": "0"}, {"PORT": "65536"},
            {"PORT": "6800"}, {"PORT": "8070"}, {"PORT": "8090"},
            {"PORT": "8091", "STREAM_PORT": "8091"},
            {"STREAM_PORT": "8081", "RCLONE_SERVE_PORT": "8081"},
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                runtime.configure(self.env(**values))

    def test_missing_credentials_name_keys_only(self):
        with self.assertRaisesRegex(ValueError, "Missing required environment variables"):
            runtime.configure({})

    def test_bad_credentials_do_not_expose_values(self):
        for key, value in (("BOT_TOKEN", "secret_value"), ("OWNER_ID", "wrong"),
                           ("TELEGRAM_API", "-1"), ("TELEGRAM_HASH", "secret_value")):
            env = self.env()
            env[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError) as caught:
                runtime.configure(env)
            self.assertNotIn(value, str(caught.exception))

    def test_diagnostic_command_needs_no_bot_credentials(self):
        runtime.configure({}, validate_bot=False)


if __name__ == "__main__":
    unittest.main()
