# Two images from one file, with separate targets:
#   app   - the Forget Me server (all project code)
#   proxy - the streaming forwarder (one file, nothing else)
# Both run as a non-root user and do not write to their own filesystem.
# Python 3.12 is used in the container; the local development minimum is 3.9.
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
RUN groupadd --gid 10001 forgetme \
 && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin forgetme

FROM base AS app
# Layout in the image: /opt/forgetme/backend (Python) and /opt/forgetme/frontend (UI).
# server.py finds the UI at ../frontend relative to its own folder.
WORKDIR /opt/forgetme/backend
COPY backend/forgetme ./forgetme
COPY frontend /opt/forgetme/frontend
RUN mkdir /data && chown 10001:10001 /data
ENV FORGETME_IN_CONTAINER=1
USER 10001:10001
EXPOSE 8080
CMD ["python3", "-m", "forgetme", "--host", "0.0.0.0", "--port", "8080", \
     "--public-port", "8765", "--data-dir", "/data"]

FROM base AS proxy
COPY backend/forgetme/proxy.py /opt/proxy/proxy.py
USER 10001:10001
EXPOSE 8080
CMD ["python3", "/opt/proxy/proxy.py", "--listen", "0.0.0.0:8080", "--upstream", "app:8080"]
