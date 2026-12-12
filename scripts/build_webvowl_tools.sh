#!/usr/bin/env bash
# Builds the two WebVOWL tools from source at pinned commits into data/raw/tools/ (once; skipped when built).
# The VOWL site refuses scripted downloads and the GitHub releases carry no binaries.
#   OWL2VOWL (OWL -> VOWL JSON)  c6331c4  -> data/raw/tools/OWL2VOWL/target/OWL2VOWL-0.3.7-shaded.jar
#   WebVOWL  (the viewer, 1.1.7)  28e7dd9  -> data/raw/tools/WebVOWL/deploy/
# The OWL API inside the OWL2VOWL jar also serves scripts/ontology_format.sh (Protege-style saving), with trove4j,
# which the shaded jar leaves out (from Maven Central into data/raw/tools/ontology-format/).
# Build tools live in their own micromamba env (locx-vowl: Node 12 for WebVOWL's webpack 1, Maven, Java 11).
set -euo pipefail
cd "$(dirname "$0")/.."
MM="${MAMBA_EXE:-$HOME/.local/bin/micromamba}"
T=data/raw/tools
"$MM" env list | grep -q "locx-vowl" || "$MM" create -y -n locx-vowl -c conda-forge "nodejs=12" maven "openjdk=11" git
mkdir -p $T
for r in OWL2VOWL:c6331c4c79 WebVOWL:28e7dd9540; do
  name=${r%%:*}; sha=${r##*:}
  [ -d $T/$name ] || git clone -q https://github.com/VisualDataWeb/$name.git $T/$name
  git -C $T/$name checkout -q $sha
done
[ -f $T/OWL2VOWL/target/OWL2VOWL-0.3.7-shaded.jar ] || \
  (cd $T/OWL2VOWL && "$MM" run -n locx-vowl mvn -q -B package -P standalone-release -DskipTests)
[ -f $T/ontology-format/trove4j-3.0.3.jar ] || \
  "$MM" run -n locx-vowl mvn -q -B dependency:copy -Dartifact=net.sf.trove4j:trove4j:3.0.3 -DoutputDirectory=$T/ontology-format
if [ ! -f $T/WebVOWL/deploy/index.html ]; then
  # --ignore-scripts: the postinstall step would fetch PhantomJS for the test runner, which the release does not need
  (cd $T/WebVOWL && "$MM" run -n locx-vowl npm install --ignore-scripts --no-audit --no-fund && "$MM" run -n locx-vowl npx grunt release)
fi
echo "[webvowl-tools] ok: $T/OWL2VOWL/target/OWL2VOWL-0.3.7-shaded.jar, $T/WebVOWL/deploy/"
