ARG UBUNTU_IMAGE=ubuntu:24.04
FROM ${UBUNTU_IMAGE}

RUN dpkg --add-architecture i386 && \
    apt-get update && \
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      fonts-liberation libgl1:i386 libgl1-mesa-dri:i386 libglx-mesa0:i386 novnc openbox \
      python3-starlette python3-uvicorn python3-websockets tigervnc-standalone-server \
      wine wine32:i386 xauth && \
    rm -rf /var/lib/apt/lists/*

ENV HOME=/state \
    WINEPREFIX=/state/wine \
    WINEARCH=win32 \
    WINEDEBUG=-all \
    LIBGL_ALWAYS_SOFTWARE=1 \
    PYTHONUNBUFFERED=1

RUN mkdir /state && chown 1000:1000 /state
WORKDIR /opt/stronghold
COPY --chown=1000:1000 app ./app

USER 1000:1000
CMD ["python3", "-m", "app.main"]
