# The tool chain in a box: Python, the locked dependencies and the browser the build checks its page with.
# The league's data is never copied in: compose.yaml mounts the repo at /app, so results land in your checkout.
FROM python:3.13-slim-bookworm

ENV PYTHONUTF8=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    HOME=/tmp

WORKDIR /app

# git names the commit in the page's footer. The mounted repo belongs to another user, and a Windows checkout may
# have CRLF line endings: neither may make a clean tree look changed. libatomic1: Playwright's own Node needs it.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git libatomic1 \
    && rm -rf /var/lib/apt/lists/* \
    && git config --system --add safe.directory /app \
    && git config --system core.autocrlf input

COPY requirements.lock ./
RUN pip install -r requirements.lock \
    && playwright install --with-deps --only-shell chromium \
    && rm -rf /var/lib/apt/lists/*

# An editable install: with the repo mounted, a code change needs no new image.
COPY pyproject.toml ./
COPY src ./src
RUN pip install -e . --no-deps

USER 1000:1000
ENTRYPOINT ["kbp"]
CMD ["--help"]
