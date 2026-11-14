"""Offline image checks. Does not authenticate to Telegram or send messages."""

from hashlib import sha256
from asyncio import sleep
import importlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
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
    WEB_ACCESS_PASSWORD="offline test with spaces; $literal",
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

# Exercise the actual service bootstrap without logging in to Telegram. Network
# access is disabled by docker run, but localhost RPC/HTTP services are real.
from bot import bot_loop
from bot.core.startup import load_configurations
from bot.core.torrent_manager import TorrentManager


async def check_services():
    Config.DISABLE_STREAM = True  # Stream requests require a live Telegram client.
    Config.DISABLE_JD = True
    Config.DISABLE_NZB = True
    try:
        await load_configurations()
        assert await TorrentManager.aria2.getVersion()
        assert await TorrentManager.qbittorrent.app.version()
        port = int(os.environ["PORT"])
        for attempt in range(80):
            try:
                with urlopen(f"http://127.0.0.1:{port}/", timeout=1) as response:
                    assert response.status == 200
                break
            except OSError:
                await sleep(0.25)
        else:
            raise RuntimeError("Web server never became ready")
        subprocess.run([sys.executable, "/opt/wzmlx/healthcheck.py"], check=True)
    finally:
        await TorrentManager.close_all()


bot_loop.run_until_complete(check_services())
print("Offline image checks passed; a live Telegram transfer is still required.")
