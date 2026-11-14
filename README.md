# WZML-X container builder

Build WZML-X once in GitHub Actions, then pull and run the image using environment
variables. This repository contains deployment files and small compatibility
patches, **not a copy of the WZML-X source tree**.

Upstream: [SilentDemonSD/WZML-X](https://github.com/SilentDemonSD/WZML-X), branch
`wzv3`. The old `weebzone/WZML-X` address redirects there.

## Build and publish

1. Keep your existing Actions secrets: `DOCKERHUB_USERNAME` and
   `DOCKERHUB_PASSWORD` (a Docker Hub access token also works as the password).
2. Open **Actions → Build and Push WZML-X Docker → Run workflow**.
3. Enter `docker_name` and `docker_tag`. Defaults are **wzmlx** and **latest**, matching
   the included deployment examples. The username comes from the existing secret.
   If you want the older workflow's image name, enter `wzml-x` instead.
4. Leave `upstream_ref=wzv3` for current upstream, or enter a tag/commit to reproduce
   an older version. Run again whenever you want upstream changes in a new image.
5. Wait for **resolve**, both **build** jobs and **publish** to succeed. The summary
   shows the image, exact upstream commit and an immutable build tag for rollback.

Actions fetches one upstream commit, checks out that exact commit on both native
AMD64 and ARM64 runners, installs dependencies during the build, and tests each
image before updating your requested Docker Hub tag. A failed test leaves that
tag unchanged. Architecture-specific `build-...-amd64` / `build-...-arm64` tags are
retained alongside the final multi-platform build tag.

Dependencies have their own cached layer. Editing upstream Python files does not
reinstall unchanged requirements. Check `refresh_dependencies` to intentionally
resolve fresh packages. A changed base image or requirements file also rebuilds
the dependency layer. The installed versions are recorded inside each image at
`/opt/wzmlx/installed-requirements.txt`.

Repository pushes affecting build/runtime files also build `wzmlx:latest`.
No scheduled builds or runtime Git pulls are enabled.

## Run on a VPS

Copy `.env.example` to `.env` and fill in these required variables:

| Variable | Value |
| --- | --- |
| `BOT_TOKEN` | Your bot token from BotFather |
| `OWNER_ID` | Your numeric Telegram user ID |
| `TELEGRAM_API` | Your Telegram API ID |
| `TELEGRAM_HASH` | The matching Telegram API hash |
| `DATABASE_URL` | Optional MongoDB URL for saved users/settings |

The examples use `vs69/wzmlx:latest`. Set `WZML_IMAGE` in `.env` if you publish under
a different account, name or tag.

```sh
docker compose pull
docker compose up -d
docker compose logs --tail=100 -f
```

Or, after filling `.env`, run without Compose:

```sh
docker run -d --name wzmlx --restart unless-stopped \
  --env-file .env -p 8080:8080 \
  -v wzmlx-downloads:/usr/src/app/downloads \
  -v wzmlx-accounts:/usr/src/app/accounts \
  vs69/wzmlx:latest
```

Use a different container name and separate volumes for another bot. Keep one
running replica per bot token. The image already includes an init process; no
privileged mode, Docker socket or host networking is required.

To update, rebuild in Actions, then run `docker compose pull && docker compose up -d`.
The bot's restart commands restart the installed code; obtaining new code or
dependencies requires a new image. Existing `UPSTREAM_REPO` values do not trigger
runtime Git pulls or package upgrades in this image.

## Docker hosting websites

Choose a persistent **container/background-worker service** supporting Linux
AMD64 or ARM64. Use your published image and add the same environment variables.
Leave the command/entrypoint override blank. If a platform requires a command,
`bot` or `python -m bot` works with this image's entrypoint.

- The web application listens on `0.0.0.0:$PORT`; default `8080`. Set the platform's
  target/container port to the same value. `EXPOSE` alone does not publish a port.
- `PORT=7860`, `PORT=8091` and other valid nonreserved ports work. The wrapper moves
  the default internal stream/rclone ports if they collide with the public port.
  Do not choose internal RPC ports `6800`, `8070` or `8090` as `PORT`.
- If overriding `STREAM_PORT` or `RCLONE_SERVE_PORT`, give them distinct ports.
  Only the main web port needs public exposure. A separate rclone serve endpoint,
  if configured, needs its own hosting route.
- Use `/` for the HTTP health path and allow at least 180 seconds for startup.
  Health checks test the real web application, not a separate always-green server.
- Set `BASE_URL` to your public HTTPS URL when using selector/streaming links.
- Keep `/usr/src/app` writable. Mount storage at `/usr/src/app/downloads` and
  `/usr/src/app/accounts`; do not mount an empty directory over the whole app.
- Root is the default. A nonroot UID with group `0` is checked by CI. Arbitrary
  forced groups and read-only filesystems require platform-specific permissions.
- The host must allow long-lived processes, outbound Telegram MTProto connections,
  and the database/download services you use. Sleeping services and request-only
  serverless functions cannot provide an always-running mirror/leech bot.

No Dockerfile can remove a hosting provider's RAM, disk, network or runtime limits.
Both CPU architectures are supported; this is not a Windows-container image.

## Upload stability and configuration

This image starts with `USE_HYPER=false`, `QUEUE_DOWNLOAD=1`, `QUEUE_UPLOAD=1`,
`QUEUE_ALL=2`, and `WZML_MAX_TRANSMISSIONS=2`. This uses the sequential upload path
and bounds simultaneous work instead of starting many file uploads at once.
These are conservative defaults, not a confirmed diagnosis of any specific crash.
Raise them only after checking the memory and disk available on your host.

Environment variables take precedence over saved MongoDB settings and `config.py`.
To change an environment-defined value permanently, change it on the hosting
platform and recreate the container. In-bot settings still work for other values.
`MEM_BUDGET` controls upstream's transfer budget in MiB; it is **not** a cap on the
whole container's memory. Leave it unset for upstream's automatic calculation.

All Telegram limits and permissions still apply. The workflow does not need or
use your bot credentials, and cannot verify a live Telegram upload. Test a small
file, then a representative large file after redeploying.

For a restart or failed upload, collect these locally (redact secrets before sharing):

```sh
docker inspect wzmlx --format 'exit={{.State.ExitCode}} oom={{.State.OOMKilled}} restarts={{.RestartCount}}'
docker logs --tail=200 wzmlx
docker stats --no-stream wzmlx
docker exec wzmlx df -h /usr/src/app/downloads
```

`OOMKilled=true` confirms a memory kill. Exit code 137 alone can also be caused by
another SIGKILL. A Telegram permission/API error, disk exhaustion and a Python
traceback require different fixes; do not assume every restart is a Docker error.

## Checks and source changes

CI checks dependency consistency, Telegram uploader imports, the bundled download
and media executables, environment precedence, actual Aria2/qBittorrent/Gunicorn
startup, the web HTTP response, custom port behavior, nonroot group-0 execution
and missing-configuration errors.
The image checks run without network access or Telegram credentials.

`container/patch_upstream.py` applies narrowly checked changes during the image
build. If an upstream change no longer matches a patch, the build stops for review
instead of publishing a partially patched image. Upstream code and its licence
remain inside the image, together with its Git history and revision labels.

For a local build, prepare the same temporary checkout first:

```sh
git clone --depth 1 --branch wzv3 https://github.com/SilentDemonSD/WZML-X.git .upstream
docker build --pull -t wzmlx-local \
  --build-arg UPSTREAM_REVISION="$(git -C .upstream rev-parse HEAD)" .
```

`.upstream/` is ignored by Git and must not be committed. Local configuration,
sessions, accounts and downloads are excluded from the Docker build context.
