#!/usr/bin/env bash
# Pack the Docker demo into one file to copy to another machine (docker/demo/README.md):
#   code the demo needs (and the ontology it reads) + compose files + the result files the app shows + the graph export
#   (scripts/demo_export.py). Never includes .env, logs, data/interim or the rest of reports/ and data/raw.
set -euo pipefail
cd "$(dirname "$0")/.."
OUT=${1:-data/release/locx_demo.tar.gz}
[[ -f data/demo_export/graphs.tsv ]] || { echo "[bundle] run 'make demo-export' first"; exit 1; }
cut -f2 data/demo_export/graphs.tsv | while read -r f; do
  [[ -f data/demo_export/$f ]] || { echo "[bundle] data/demo_export/$f missing"; exit 1; }
done
mkdir -p "$(dirname "$OUT")"
tar czf "$OUT" --exclude=__pycache__ --exclude='*.pyc' --transform 's|^|locx_demo/|' \
  compose.yaml .dockerignore docker/demo config.yaml .streamlit locx ontology/locx.owl.ttl queries app data/rdf/loaded.json \
  reports/{precision,silver_eval,rdf_stats,synonym_stats,verdicts,kg_schema}.json reports/fig_kg_*.svg \
  data/webvowl/locx_webvowl.html data/raw/obo/eco_2026-07-10.owl \
  data/demo_export/graphs.tsv $(cut -f2 data/demo_export/graphs.tsv | sed 's|^|data/demo_export/|')
./scripts/data_checksums.sh "$OUT"
echo "[bundle] $OUT ($(( $(stat -c %s "$OUT") / 1000000 )) MB); on the other machine: tar xzf $(basename "$OUT") && cd locx_demo && docker compose up --build"
