"""Small, checked deployment patches; upstream source stays outside this repo."""

import ast
from pathlib import Path
import sys


def replace_checked(root, filename, old, new, count=1):
    path = root / filename
    text = path.read_text()
    if text.count(old) != count:
        raise RuntimeError(
            f"Upstream changed: review the {filename} deployment patch before publishing"
        )
    path.write_text(text.replace(old, new))


def patch(root):
    # Both config.py and MongoDB previously validated/overwrote values before
    # considering environment settings. Hosting variables must win in this image.
    anchor = '        for key in ["BOT_TOKEN", "OWNER_ID", "TELEGRAM_API", "TELEGRAM_HASH"]:\n'
    replace_checked(
        root, "bot/core/config_manager.py", anchor,
        "        cls.load_env()  # Container environment takes precedence.\n" + anchor,
        count=2,
    )

    # /restart invokes update.py too. Do not change code/dependencies underneath
    # a tested image, or discard its licence/source files during a restart.
    replace_checked(
        root, "update.py", "def main():\n    _setup_logging()",
        'def main():\n'
        '    print("Image-managed WZML-X: rebuild in Actions and redeploy to update.")\n'
        '    return\n'
        '    _setup_logging()',
    )
    (root / "start.sh").write_text(
        '#!/bin/sh\nexec /wzvenv/bin/python /opt/wzmlx/runtime.py bot\n'
    )

    # The original command assumes /root is writable, even under a hosted UID.
    replace_checked(
        root, "bot/core/startup.py", "cp .netrc /root/.netrc",
        'cp .netrc "$HOME/.netrc"',
    )
    replace_checked(
        root, "bot/core/startup.py", "chmod +x setpkgs.sh && ./setpkgs.sh",
        "bash ./setpkgs.sh",
    )
    # Pass web passwords through the environment, not through shell interpolation.
    replace_checked(
        root, "bot/core/startup.py",
        '        env = f"WEB_ACCESS_PASSWORD={access_pwd} "\n'
        '        bot_loop.create_task(cmd_exec(\n'
        '            f"{env}gunicorn -k uvicorn.workers.UvicornWorker -w 1 web.wserver:app --bind 0.0.0.0:{PORT}",\n'
        '            shell=True,\n'
        '        ))',
        '        environ["WEB_ACCESS_PASSWORD"] = access_pwd\n'
        '        bot_loop.create_task(cmd_exec([\n'
        '            "gunicorn", "-k", "uvicorn.workers.UvicornWorker", "-w", "1",\n'
        '            "web.wserver:app", "--bind", f"0.0.0.0:{PORT}",\n'
        '        ]))',
    )
    replace_checked(
        root, "bot/core/tg_client.py", "from ast import literal_eval\n",
        "from ast import literal_eval\nfrom os import getenv\n",
    )
    replace_checked(
        root, "bot/core/tg_client.py", '"max_concurrent_transmissions": 100,',
        '"max_concurrent_transmissions": int(getenv("WZML_MAX_TRANSMISSIONS", "2")),',
    )
    for filename in (
        "bot/core/config_manager.py", "bot/core/startup.py", "bot/core/tg_client.py", "update.py"
    ):
        ast.parse((root / filename).read_text(), filename=filename)


if __name__ == "__main__":
    patch(Path(sys.argv[1]).resolve())
