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

# Actions checks out upstream into this ignored build-only directory.
# Keep dependencies in their own layer so source-only updates reuse them.
COPY .upstream/requirements.txt ./requirements.txt
RUN --mount=type=cache,target=/root/.cache/uv \
    UV_CACHE_DIR=/root/.cache/uv uv pip install --python /wzvenv/bin/python -r requirements.txt \
    && uv pip check --python /wzvenv/bin/python

COPY .upstream/ ./
COPY container/ /opt/wzmlx/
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
