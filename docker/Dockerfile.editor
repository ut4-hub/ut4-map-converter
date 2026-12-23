# Headless UE5.8 UT editor runtime image used by run_editor.sh /
# run_editor_mainloop.sh / rebake.sh (python commandlets, ticking editor,
# Lightmass bake, cook, UnrealPak).  The engine + project are bind-mounted at
# /ue; this image only carries the shared-library runtime the prebuilt Linux
# editor binaries link against (CEF/Slate deps + lavapipe software Vulkan for
# -RenderOffscreen / -AllowCommandletRendering legs).
#
#   docker build -t ut4-mapport-editor:latest -f docker/Dockerfile.editor docker
#
# Override the image the scripts use with MAPPORT_EDITOR_IMAGE.
FROM ubuntu:22.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl python3 xdg-user-dirs unzip zip \
      libssl3 libxml2 zlib1g libncurses5 libuuid1 \
      libsdl2-2.0-0 libvulkan1 mesa-vulkan-drivers vulkan-tools \
      libgl1 libglu1-mesa libegl1 libgbm1 libdrm2 \
      libx11-6 libxcursor1 libxrandr2 libxinerama1 libxi6 libxext6 \
      libxcomposite1 libxdamage1 libxfixes3 libxkbcommon0 libxss1 libxtst6 \
      libfreetype6 libfontconfig1 \
      libnss3 libnspr4 libatk1.0-0 libatk-bridge2.0-0 libatspi2.0-0 \
      libpango-1.0-0 libpangocairo-1.0-0 libcairo2 libcups2 libasound2 \
      libdbus-1-3 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 1000 -s /bin/bash builder
USER builder
WORKDIR /ue
CMD ["/bin/bash"]
