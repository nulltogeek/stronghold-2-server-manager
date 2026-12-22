ARG UBUNTU_IMAGE=ubuntu:24.04
FROM ${UBUNTU_IMAGE}

ARG UBUNTU_APT_MIRROR=https://reg.lmngtechteam.com/apt/ubuntu/

# Ubuntu's minimal image needs a CA bundle for its first HTTPS APT request.
COPY --from=reg.lmngtechteam.com/moby/buildkit@sha256:7d02292556e66feea6d2d89b7ec143503b57e4f59a4efc6b7ece8547e4d3e5be \
    /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt

WORKDIR /opt/stronghold
COPY --chown=1000:1000 app ./app

RUN sed -i "s|^URIs: .*|URIs: $UBUNTU_APT_MIRROR|" /etc/apt/sources.list.d/ubuntu.sources && \
    dpkg --add-architecture i386 && \
    apt-get update && \
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      ca-certificates fonts-liberation libgl1:i386 libgl1-mesa-dri:i386 libglx-mesa0:i386 novnc openbox \
      python3-starlette python3-uvicorn python3-websockets tigervnc-standalone-server \
      wine wine32:i386 xauth && \
    rm -rf /var/lib/apt/lists/* && \
    install -d -o 1000 -g 1000 /state

ENV HOME=/state \
    WINEPREFIX=/state/wine \
    WINEARCH=win32 \
    WINEDEBUG=-all \
    LIBGL_ALWAYS_SOFTWARE=1 \
    PYTHONUNBUFFERED=1

USER 1000:1000
CMD ["python3", "-m", "app.main"]
