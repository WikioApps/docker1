# syntax=docker/dockerfile:1
ARG BASE_IMAGE=mysterysd/wzmlx:wzadv
FROM ${BASE_IMAGE}

USER root
ENV PATH="/wzvenv/bin:${PATH}" \
    VIRTUAL_ENV=/wzvenv \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONFAULTHANDLER=1 \
    MALLOC_ARENA_MAX=2 \
    HOME=/usr/src/app/.home \
    XDG_CONFIG_HOME=/usr/src/app/.home/.config \
    XDG_CACHE_HOME=/usr/src/app/.home/.cache \
    XDG_DATA_HOME=/usr/src/app/.home/.local/share \
    PORT=8080 \
    USE_HYPER=false \
    QUEUE_ALL=2 \
    QUEUE_DOWNLOAD=1 \
    QUEUE_UPLOAD=1 \
    WZML_MAX_TRANSMISSIONS=2

WORKDIR /usr/src/app

RUN apt-get update \
    && apt-get install -y --no-install-recommends tini \
    && rm -rf /var/lib/apt/lists/*

# Actions supplies a fresh upstream checkout as the Docker build context.
# Keep dependencies in their own layer so source-only updates reuse them.
COPY requirements.txt ./requirements.txt
RUN --mount=type=cache,target=/root/.cache/uv \
    UV_CACHE_DIR=/root/.cache/uv uv pip install --python /wzvenv/bin/python -r requirements.txt \
    && uv pip check --python /wzvenv/bin/python

COPY . ./

# Runtime helpers are embedded here; no separate repository files are needed.
COPY <<'WZML_PATCH_PY' /opt/wzmlx/patch_upstream.py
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
WZML_PATCH_PY

COPY <<'WZML_RUNTIME_PY' /opt/wzmlx/runtime.py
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
WZML_RUNTIME_PY

COPY <<'WZML_HEALTH_PY' /opt/wzmlx/healthcheck.py
import os
import sys
from urllib.request import urlopen

try:
    with urlopen(f"http://127.0.0.1:{int(os.environ.get('PORT', '8080'))}/", timeout=3) as response:
        sys.exit(0 if response.status == 200 else 1)
except Exception:
    sys.exit(1)
WZML_HEALTH_PY

RUN python /opt/wzmlx/patch_upstream.py /usr/src/app \
    && python -m compileall -q bot web sabnzbdapi myjd /opt/wzmlx \
    && uv pip freeze --python /wzvenv/bin/python > /opt/wzmlx/installed-requirements.txt \
    && mkdir -p accounts downloads .home \
    && chgrp -R 0 /usr/src/app \
    && chmod -R g=u /usr/src/app

ARG UPSTREAM_REVISION=unknown
ARG WRAPPER_REVISION=unknown
LABEL org.opencontainers.image.source="https://github.com/WikioApps/docker1" \
    org.opencontainers.image.revision="${WRAPPER_REVISION}" \
    io.wikio.wzmlx.upstream="https://github.com/SilentDemonSD/WZML-X" \
    io.wikio.wzmlx.upstream.revision="${UPSTREAM_REVISION}"

EXPOSE 8080
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=30s --timeout=5s --start-period=180s --retries=3 \
    CMD ["/wzvenv/bin/python", "/opt/wzmlx/healthcheck.py"]

ENTRYPOINT ["/usr/bin/tini", "-g", "--", "/wzvenv/bin/python", "/opt/wzmlx/runtime.py"]
CMD ["bot"]
