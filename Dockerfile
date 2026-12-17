# YARATS in a container. Two targets:
#
#   app    the site (the default): Python, OpenCV, pypdfium2 and the TeX Live packages the
#          sheets need. Runs as an unprivileged user; the data folder is /data.
#   test   app plus the dev tools, Node.js and the tests: the whole suite, against exactly
#          what runs in production (TeX Live, OpenCV and Python versions included).
#
#   docker build --target test -t yarats-test . && docker run --rm yarats-test
#
# compose.yaml runs the app behind Caddy (HTTPS), with a backup service. See docs/deploy.md.

# Debian 13 (trixie): supported until 2030. Changing it is part of the yearly upkeep
# (docs/agents/maintenance.md); the tests in the test target must pass on the new one.
FROM python:3.13-slim-trixie AS app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TEXMFVAR=/tmp/texmf-var \
    HOME=/tmp

# pdflatex and the packages yarats-irat.sty and yarats-trat.sty load (tikz, qrcode, mathpazo,
# mhchem, cancel, gensymb, enumitem, eso-pic, xstring, ...), and for the results' exports
# (yarats-results.sty) beamer, pgfplots and standalone; libGL and GLib for OpenCV;
# tzdata, so that the site shows local times (TZ in compose.yaml).
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      texlive-latex-base texlive-latex-recommended texlive-latex-extra texlive-pictures \
      texlive-fonts-recommended texlive-science texlive-plain-generic \
      libgl1 libglib2.0-0t64 tzdata \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --uid 1000 --no-create-home --shell /usr/sbin/nologin yarats

WORKDIR /app
COPY deploy/constraints.txt deploy/constraints.txt
COPY pyproject.toml README.md ./
COPY latex latex
COPY yarats yarats
# The offline recovery script (recovery/README.md): run in the container when the database is lost.
COPY recovery recovery
# Editable, so that the package finds latex/ beside it (yarats.LATEX_DIR). Readable by the
# site's user whatever the files' modes were in the checkout; writable by nobody.
RUN pip install --no-cache-dir -c deploy/constraints.txt -e ".[web]" \
 && chmod -R a+rX,go-w /app

# What the site's version page shows (deploy/update.sh passes the git commit).
ARG YARATS_VERSION=unknown
ENV YARATS_VERSION=${YARATS_VERSION}

USER yarats
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/login', timeout=4)"
CMD ["yarats-web", "--data", "/data", "serve", "--host", "0.0.0.0", "--port", "8000"]


FROM app AS test
USER root
RUN apt-get update \
 && apt-get install -y --no-install-recommends nodejs npm \
 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir -c deploy/constraints.txt -e ".[dev]"
COPY tests tests
COPY examples examples
COPY demo demo
COPY tools tools
RUN cd tests/js && npm install --no-audit --no-fund
RUN chown -R yarats /app
USER yarats
CMD ["sh", "-c", "ruff check yarats recovery tests tools && python -m pytest -q"]
