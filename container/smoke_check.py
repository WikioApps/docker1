"""Offline image checks. Does not authenticate to Telegram or send messages."""

from hashlib import sha256
import importlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from urllib.request import urlopen

sys.path.insert(0, "/usr/src/app")
os.environ.update(
    BOT_TOKEN="123456:TEST_ONLY_NOT_A_REAL_TOKEN",
    OWNER_ID="123456",
    TELEGRAM_API="123456",
    TELEGRAM_HASH="0" * 32,
    DATABASE_URL="",
    USE_HYPER="false",
    QUEUE_UPLOAD="1",
)

from bot.core.config_manager import BinConfig, Config

Config.load()
Config.load_dict({"USE_HYPER": True, "QUEUE_UPLOAD": 99, "OWNER_ID": 0})
assert Config.USE_HYPER is False, "Saved database settings overrode the environment"
assert Config.QUEUE_UPLOAD == 1
assert Config.OWNER_ID == 123456

for name in (
    "wz_bin", "pyrogram", "uvloop", "magic", "gunicorn", "uvicorn.workers",
    "bot.core.startup", "bot.core.handlers",
    "bot.helper.mirror_leech_utils.upload_utils.telegram_uploader",
    "web.wserver",
):
    importlib.import_module(name)
    print(f"Import OK: {name}", flush=True)

from bot.core.tg_client import TgClient

client = TgClient.wztgClient("offline-smoke", bot_token=os.environ["BOT_TOKEN"])
assert client.max_concurrent_transmissions == 2

for name, flag in (
    (BinConfig.ARIA2_NAME, "--version"),
    (BinConfig.QBIT_NAME, "--version"),
    (BinConfig.FFMPEG_NAME, "-version"),
    (BinConfig.RCLONE_NAME, "version"),
    ("7z", "i"),
):
    assert shutil.which(name), f"Missing executable: {name}"
    result = subprocess.run([name, flag], capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise RuntimeError(f"{name} failed: {result.stderr[-2000:]}")
    print(f"Executable OK: {name}", flush=True)

before = sha256(Path("requirements.txt").read_bytes()).hexdigest()
subprocess.run([sys.executable, "update.py"], check=True, timeout=15)
assert Path("LICENSE").is_file()
assert sha256(Path("requirements.txt").read_bytes()).hexdigest() == before

# Exercise the real web application on the hosting PORT, with upstream's external
# service connections disabled only for this offline test.
port = int(os.environ["PORT"])
with subprocess.Popen([
    sys.executable, "-m", "uvicorn", "web.wserver:app", "--host", "0.0.0.0",
    "--port", str(port), "--lifespan", "off",
]) as server:
    try:
        for attempt in range(60):
            if server.poll() is not None:
                raise RuntimeError("Web process exited before becoming ready")
            try:
                with urlopen(f"http://127.0.0.1:{port}/", timeout=1) as response:
                    assert response.status == 200
                break
            except OSError:
                time.sleep(0.25)
        else:
            raise RuntimeError("Web server never became ready")
        subprocess.run([sys.executable, "/opt/wzmlx/healthcheck.py"], check=True)
    finally:
        server.terminate()
        server.wait(timeout=10)
print("Offline image checks passed; a live Telegram transfer is still required.")
