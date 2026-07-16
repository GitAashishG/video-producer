# Validates Linux support: runs install.sh, then a title-only smoke render/verify
# on Ubuntu — proves fonts + neural TTS + music + mux + loudness work with no Mac.
#
#   docker build -t video-producer-linux .
#
# Heavy + one-time by design (cost-insensitive, quality-biased): installs ffmpeg /
# espeak-ng / tesseract, builds whisper.cpp from source, downloads whisper + Kokoro
# models. A successful build == Linux is green.
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive \
    VIDEO_PRODUCER_HOME=/opt/video-producer
ENV PATH=/root/.local/bin:${PATH}

# Minimal bootstrap; install.sh installs the real system deps (ffmpeg, espeak-ng,
# tesseract, libsndfile, cmake/build tools) via apt.
RUN apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends \
      bash ca-certificates curl python3 python3-venv \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/video-producer
COPY . /opt/video-producer

# System deps + venv + models + whisper.cpp build + skill install + doctor.
RUN bash install.sh

# Smoke gate: any failure (missing tool/model/font, bad render, failed loudness
# check) makes the build fail.
RUN vid doctor \
 && vid validate test/smoke.yaml \
 && vid render  test/smoke.yaml --quality draft \
 && vid verify  test/out/smoke.mp4 --wh 1920x1080 --fps 30 \
 && echo "==> LINUX SMOKE OK"

CMD ["bash"]
