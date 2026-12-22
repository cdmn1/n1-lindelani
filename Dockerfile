FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential texinfo autoconf automake bison flex gawk \
    libtool libtool-bin libgmp-dev libmpfr-dev libmpc-dev libisl-dev \
    unzip xz-utils bzip2 patch curl wget git cmake python3 python3-venv python3-pip ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY naomi/docker-build-entrypoint.sh /usr/local/bin/docker-build-entrypoint
RUN chmod 0755 /usr/local/bin/docker-build-entrypoint

WORKDIR /work
ENTRYPOINT ["/usr/local/bin/docker-build-entrypoint"]
