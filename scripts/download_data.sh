#!/usr/bin/env bash
# Download our published data (config data_release.url), check it against scripts/data_release.sha256 and unpack it.
#   scripts/download_data.sh demo       # finished graph + demo code -> ./locx_demo/ (then: docker compose up --build)
#   scripts/download_data.sh pipeline   # pipeline inputs + model outputs -> data/ and reports/ of this clone
# LOCX_DATA_URL overrides the address (file:///some/folder works for a copy you already have).
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-}" in
  demo)     F=locx_demo.tar.gz ;;
  pipeline) F=locx_pipeline_data.tar.gz ;;
  *) echo "usage: $0 demo|pipeline"; exit 2 ;;
esac
URL=${LOCX_DATA_URL:-$(sed -n '/^data_release:/,/^[a-z]/s/^ *url: *\([^ #]*\).*/\1/p' config.yaml)}
D=data/release; mkdir -p $D
# compute and compare instead of "sha256sum -c": macOS's sha256sum lacks --status and prints BSD format
if command -v sha256sum >/dev/null; then SHA=(sha256sum); else SHA=(shasum -a 256); fi
check() {
  WANT=$(grep "  $F\$" scripts/data_release.sha256 | cut -d' ' -f1)
  [[ -n $WANT && $("${SHA[@]}" "$D/$F" | grep -oE '[0-9a-f]{64}' | head -1) == "$WANT" ]]
}
if [[ ! -f $D/$F ]] || ! check; then
  echo "[data] downloading $URL/$F"
  curl -fL --retry 3 -o "$D/$F.part" "$URL/$F" || { echo "[data] could not download $URL/$F"; exit 1; }
  mv "$D/$F.part" "$D/$F"
  check || { echo "[data] $D/$F does not match scripts/data_release.sha256"; exit 1; }
fi
echo "[data] $F: checksum ok"
if [[ $1 == demo ]]; then
  tar xzf $D/$F
  echo "[data] next: cd locx_demo && docker compose up --build"
else
  # never overwrite a pipeline that already has results
  if [[ -e data/interim/papers.jsonl ]]; then echo "[data] data/interim/papers.jsonl exists: this clone already has data, nothing unpacked"; exit 1; fi
  tar xzf $D/$F
  echo "[data] unpacked; next: README, 'Rebuild the graph from our data'"
fi
