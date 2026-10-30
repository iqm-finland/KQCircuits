FROM ubuntu:24.04@sha256:73b999393d07f2bf65a40373778a44dc9a6d54ad7718d29247d8ff9413c4d6a8

LABEL version="0.4"
LABEL description="KQCircuits image for CLI and CI"
LABEL org.opencontainers.image.source https://github.com/iqm-finland/KQCircuits

WORKDIR /kqc
ENV DISPLAY :99
ENV XDG_RUNTIME_DIR=/tmp
ARG DEBIAN_FRONTEND=noninteractive
ARG KL_FILE=klayout_0.30.5-1_amd64.deb
ARG KL_HASH=c63629bdebe20261c2cfaaa0827c6ab8

RUN apt-get update && apt-get install -y apt-utils && apt-get upgrade -y && \
    apt-get install -y wget xvfb python-is-python3 python3-pip python3-venv git libcurl4 libglu1-mesa libxft-dev jq shellcheck graphviz ca-certificates && \
    wget -q https://www.klayout.org/downloads/Ubuntu-24/$KL_FILE && \
    echo "$KL_HASH  $KL_FILE" > klayout.md5 && \
    md5sum --check klayout.md5  && \
    apt-get install -y ./$KL_FILE && \
    apt-get clean -y && rm -rf /var/lib/apt/lists/* ./klayout* && apt-get clean && \
    rm -rf /usr/lib/python3/dist-packages/klayout /usr/lib/python3/dist-packages/klayout.egg-info && \
    python -m venv /usr/local/ci-env

# build from parent directory with -f ci/Dockerfile
COPY . /kqc
RUN ci/init_kqc.sh

ENTRYPOINT ["/bin/sh", "ci/run_script.sh"]
