"""Configure the container, then exec the requested process without downloading code."""

import os
from pathlib import Path
import re
import sys
import tempfile


def integer(env, name, default, minimum=1, maximum=65535):
    value = env.get(name, str(default)).strip()
    if not value.isdecimal() or not minimum <= int(value) <= maximum:
        raise ValueError(f"{name} must be an integer from {minimum} to {maximum}")
    env[name] = str(int(value))
    return int(value)


def configure(env, validate_bot=True):
    if validate_bot:
        required = ("BOT_TOKEN", "OWNER_ID", "TELEGRAM_API", "TELEGRAM_HASH")
        missing = [key for key in required if not env.get(key, "").strip()]
        if missing:
            raise ValueError("Missing required environment variables: " + ", ".join(missing))
        for key in required:
            env[key] = env[key].strip()
        if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", env["BOT_TOKEN"]):
            raise ValueError("BOT_TOKEN has an invalid format")
        integer(env, "OWNER_ID", 0, maximum=2**63 - 1)
        integer(env, "TELEGRAM_API", 0, maximum=2**31 - 1)
        if not re.fullmatch(r"[0-9a-fA-F]{32}", env["TELEGRAM_HASH"]):
            raise ValueError("TELEGRAM_HASH must contain 32 hexadecimal characters")

    port = integer(env, "PORT", 8080)
    # These are hardcoded internal RPC ports in upstream.
    reserved = {6800, 8070, 8090}
    if port in reserved:
        raise ValueError("PORT conflicts with an internal service; use 8080 or another free port")
    used = reserved | {port}
    for key, default in (("RCLONE_SERVE_PORT", 8081), ("STREAM_PORT", 8091)):
        if not env.get(key, "").strip():
            while default in used:
                default += 1
            env[key] = str(default)
        value = integer(env, key, default)
        if value in used:
            raise ValueError(f"{key} conflicts with another container service port")
        used.add(value)
    integer(env, "WZML_MAX_TRANSMISSIONS", 2, maximum=100)


def main():
    args = sys.argv[1:]
    is_bot = not args or args == ["bot"] or (
        len(args) == 3 and args[1:] == ["-m", "bot"]
    )
    try:
        configure(os.environ, validate_bot=is_bot)
        os.chdir("/usr/src/app")
        for directory in ("downloads", "accounts", os.environ["HOME"]):
            Path(directory).mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryFile(dir=directory):
                pass
        if is_bot:
            # Errors name the directory; never print environment values/secrets.
            with tempfile.TemporaryFile(dir="."):
                pass
            print(
                "Starting WZML-X from the built image; "
                f"PORT={os.environ['PORT']}, STREAM_PORT={os.environ['STREAM_PORT']}",
                flush=True,
            )
            args = [sys.executable, "-m", "bot"]
        os.execvpe(args[0], args, os.environ)
    except (OSError, ValueError) as error:
        print(f"Container startup error: {error}", file=sys.stderr, flush=True)
        sys.exit(78)


if __name__ == "__main__":
    main()
