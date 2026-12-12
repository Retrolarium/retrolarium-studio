# Only build/packaging tools; the application still uses the Lucid LLVM ABI.
ARG SDK_IMAGE=retrolarium-sdk-required
FROM ${SDK_IMAGE}
COPY cacert.pem /opt/retrolarium-cacert.pem
RUN rm -f /etc/apt/sources.list.d/* && \
    printf 'deb [check-valid-until=no] https://snapshot.debian.org/archive/debian/20261201T000000Z/ bookworm main\n' > /etc/apt/sources.list && \
    printf 'deb [check-valid-until=no] https://snapshot.debian.org/archive/debian-security/20261201T000000Z/ bookworm-security main\n' >> /etc/apt/sources.list && \
    printf 'Acquire::https::CaInfo "/opt/retrolarium-cacert.pem";\n' > /etc/apt/apt.conf.d/99-retrolarium-ca && \
    apt-get -o Acquire::Check-Valid-Until=false update && \
    apt-get install -y --no-install-recommends \
      libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxi-dev libxinerama-dev \
      libasound2-dev libpulse-dev libfontconfig1-dev libfreetype-dev libgl-dev libsdl2-ttf-dev patchelf \
      libxkbcommon-dev libxkbcommon-x11-dev libxcb-icccm4 libxcb-image0 \
      libxcb-keysyms1 libxcb-render-util0 xvfb xauth cpio && \
    dpkg-query -W > /opt/retrolarium-build-packages.txt && \
    rm -rf /var/lib/apt/lists/*
ENV CC=/opt/llvm-21/bin/clang CXX=/opt/llvm-21/bin/clang++
