#!/usr/bin/env bash
# Build a self-contained offline copy of the Docker demo, e.g. for a USB stick:
# both images saved to tar, with the database already loaded inside the Fuseki image
# (docker/demo/Dockerfile.usb), so the receiving machine needs Docker and nothing else:
# no internet, no build, no first-start load. It starts with "sh start.sh" (start.bat on Windows).
#
#   scripts/usb_bundle.sh [DEMO_DIR] [OUT_DIR]      # defaults: locx_demo locx_usb
#
# Run it on a machine with Docker (not the GPU server): clone the repository, "make data-demo",
# then this script. Copy OUT_DIR (~15 GB) to an exFAT or NTFS stick; FAT32 cannot hold a file
# over 4 GB. The images run on the CPU family they were built on (Intel/AMD vs Apple Silicon);
# LOCX_USB_PLATFORM=linux/amd64 (or linux/arm64) cross-builds, slowly, under emulation.
set -euo pipefail
cd "$(dirname "$0")/.."
DEMO=${1:-locx_demo}
OUT=${2:-locx_usb}
TAG=${LOCX_USB_TAG:-usb-$(date +%Y-%m)}
# a string, not an array: macOS bash 3.2 treats an empty array as unbound under set -u
PLATFORM_OPT=${LOCX_USB_PLATFORM:+--platform $LOCX_USB_PLATFORM}

docker info >/dev/null 2>&1 || { echo "[usb] Docker is not reachable: start Docker Desktop (or the docker service) and retry"; exit 1; }
docker compose version >/dev/null 2>&1 || { echo "[usb] Docker Compose v2 ('docker compose') is missing"; exit 1; }
[[ -f $DEMO/data/demo_export/graphs.tsv && -f $DEMO/docker/demo/Dockerfile.fuseki ]] || {
  echo "[usb] $DEMO is not an unpacked demo bundle: run 'make data-demo' first (docker/demo/README.md)"; exit 1; }
# a bundle made before Dockerfile.usb existed contains neither it nor the .dockerignore line
# that lets data/demo_export into the build context; take this repository's copies
for f in docker/demo/Dockerfile.usb .dockerignore; do
  cmp -s "$f" "$DEMO/$f" 2>/dev/null || cp "$f" "$DEMO/$f"
done

echo "[usb] building the images (tag $TAG) ..."
docker build $PLATFORM_OPT -t "locx-demo-app:$TAG" -f "$DEMO/docker/demo/Dockerfile.app" "$DEMO"
docker build $PLATFORM_OPT -t "locx-demo-fuseki-base:$TAG" -f "$DEMO/docker/demo/Dockerfile.fuseki" "$DEMO"
echo "[usb] loading the database into the Fuseki image (a few minutes) ..."
docker build $PLATFORM_OPT -t "locx-demo-fuseki:$TAG" -f "$DEMO/docker/demo/Dockerfile.usb" \
  --build-arg "BASE=locx-demo-fuseki-base:$TAG" --build-arg "LOAD_XMX=${LOCX_USB_LOAD_XMX:-4g}" "$DEMO"

mkdir -p "$OUT/images"
echo "[usb] saving the images to $OUT/images (the Fuseki one is ~14 GB) ..."
docker save -o "$OUT/images/locx-demo-fuseki.tar" "locx-demo-fuseki:$TAG"
docker save -o "$OUT/images/locx-demo-app.tar" "locx-demo-app:$TAG"

ARCH=$(docker version -f '{{.Server.Arch}}' 2>/dev/null || echo unknown)
case $ARCH in
  amd64) CHIP="Intel/AMD (x86-64)" ;;
  arm64) CHIP="ARM, e.g. Apple Silicon" ;;
  *)     CHIP="$ARCH" ;;
esac

cat > "$OUT/compose.yaml" <<EOF
# locx demo from the saved images (see README.md next to this file): sh start.sh, then http://localhost:8501
name: locx-usb

services:
  fuseki:
    image: locx-demo-fuseki:@TAG@            # database baked into the image, starts in seconds
    environment:
      JVM_ARGS: \${FUSEKI_JVM_ARGS:--Xmx4g}
    ports:
      - "127.0.0.1:3030:3030"                # Fuseki's query page (read-only); local machine only
    healthcheck:
      test: ["CMD", "curl", "-sf", "http://localhost:3030/\$\$/ping"]
      interval: 5s
      timeout: 5s
      retries: 24
      start_period: 3m

  demo:
    image: locx-demo-app:@TAG@
    depends_on:
      fuseki: { condition: service_healthy }
    ports:
      - "127.0.0.1:8501:8501"
EOF

cat > "$OUT/start.sh" <<'EOF'
#!/bin/sh
# Start the locx demo from this folder (no internet needed): sh start.sh
set -eu
cd "$(dirname "$0")"
docker info >/dev/null 2>&1 || { echo "Docker is not reachable: start Docker Desktop (or the docker service) and run this again."; exit 1; }
docker compose version >/dev/null 2>&1 || { echo "Docker Compose v2 (the 'docker compose' command) is missing."; exit 1; }
for IMG in locx-demo-fuseki:@TAG@ locx-demo-app:@TAG@; do
  if ! docker image inspect "$IMG" >/dev/null 2>&1; then
    F=images/$(echo "$IMG" | cut -d: -f1).tar
    echo "[usb] loading $IMG from $F into Docker (first time only; minutes from a USB stick) ..."
    docker load -i "$F"
  fi
done
echo "[usb] starting; open http://localhost:8501 (Ctrl-C stops it)"
exec docker compose up
EOF
chmod +x "$OUT/start.sh"

sed 's/$/\r/' > "$OUT/start.bat" <<'EOF'
@echo off
rem Start the locx demo from this folder (no internet needed). Needs Docker Desktop.
cd /d "%~dp0"
docker info >nul 2>&1
if errorlevel 1 (echo Docker is not reachable: start Docker Desktop and run this again. & pause & exit /b 1)
docker image inspect locx-demo-fuseki:@TAG@ >nul 2>&1
if errorlevel 1 (echo Loading the database image into Docker, first time only... & docker load -i images\locx-demo-fuseki.tar)
docker image inspect locx-demo-app:@TAG@ >nul 2>&1
if errorlevel 1 (echo Loading the demo image... & docker load -i images\locx-demo-app.tar)
echo Starting; open http://localhost:8501 - closing this window stops the demo.
docker compose up
pause
EOF

cat > "$OUT/README.md" <<EOF
# locx demo (offline copy)

Protein subcellular-localization claims extracted from PubMed abstracts by a local LLM, grounded to
UniProt and GO, stored with provenance and compared with GOA: a knowledge graph (Apache Jena Fuseki)
and a Streamlit demo. Everything is in this folder; nothing is downloaded.

## Run it

1. Install and start Docker (Docker Desktop on macOS/Windows, Docker Engine on Linux).
   It needs about 16 GB of free disk and 6 GB of memory for Docker.
2. macOS/Linux: open a terminal in this folder and run \`sh start.sh\`.
   Windows: double-click \`start.bat\`.
3. Open http://localhost:8501 — the demo. Fuseki's own query page (read-only) is at http://localhost:3030.

The first start copies the two images (~15 GB) from this folder into Docker, which takes a few minutes
from a USB stick; later starts take seconds. Copying this folder onto the computer first makes it faster.
Stop with Ctrl-C (or \`docker compose down\` in this folder).

Built for $CHIP computers; on a different CPU family it runs slowly or not at all.

| Problem | Fix |
|---|---|
| Port 8501 or 3030 in use | change the left number in \`ports:\` in compose.yaml, e.g. "127.0.0.1:8601:8501" |
| Containers stop (out of memory) | give Docker more memory |

To remove everything afterwards: \`docker compose down\` in this folder, then
\`docker rmi locx-demo-fuseki:@TAG@ locx-demo-app:@TAG@\`.

Source code and data: https://github.com/buseg/ProteinLocationProvenance
EOF

sed -i.bak "s/@TAG@/$TAG/g" "$OUT/compose.yaml" "$OUT/start.sh" "$OUT/start.bat" "$OUT/README.md" && rm -f "$OUT"/*.bak

# GNU "hash  file" lines whatever the local tool prints (macOS's sha256sum uses BSD format)
if command -v sha256sum >/dev/null; then SHA=(sha256sum); else SHA=(shasum -a 256); fi
(cd "$OUT" && for f in images/*.tar compose.yaml start.sh start.bat README.md; do
  printf '%s  %s\n' "$("${SHA[@]}" "$f" | grep -oE '[0-9a-f]{64}' | head -1)" "$f"
done > checksums.sha256)

echo "[usb] done: $OUT ($(du -sh "$OUT" | cut -f1)), images for $CHIP"
echo "[usb] copy the whole folder to an exFAT or NTFS stick (FAT32 cannot hold the big file);"
echo "[usb] on the other machine: sh start.sh (macOS/Linux) or start.bat (Windows)"
