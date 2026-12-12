#!/usr/bin/env bash
# Re-saves ontology/locx.owl.ttl the way Protege saves it (scripts/ProtegeTurtle.java, OWL API Turtle writer), so the
# file looks the same whether it was last edited by hand or in Protege. The file is replaced only when the written
# copy has every axiom of the original (checked by the program).
# Needs the OWL API from the WebVOWL tools build (make webvowl-tools) and Java from env locx-vowl.
set -euo pipefail
cd "$(dirname "$0")/.."
MM="${MAMBA_EXE:-$HOME/.local/bin/micromamba}"
T=data/raw/tools/ontology-format
OWLAPI=data/raw/tools/OWL2VOWL/target/OWL2VOWL-0.3.7-shaded.jar
CP="$OWLAPI:$T/trove4j-3.0.3.jar"
SRC=ontology/locx.owl.ttl
[ -f $OWLAPI ] && [ -f $T/trove4j-3.0.3.jar ] || { echo "[ontology-format] run make webvowl-tools first"; exit 1; }
if [ ! -f $T/ProtegeTurtle.class ] || [ scripts/ProtegeTurtle.java -nt $T/ProtegeTurtle.class ]; then
  "$MM" run -n locx-vowl javac -nowarn -cp "$CP" -d $T scripts/ProtegeTurtle.java
fi
# the imported ontologies are not loaded: their IRIs, read from the file
IMPORTS=$("$MM" run -n locx python -c "
from rdflib import Graph, OWL
print(','.join(sorted(str(o) for o in Graph().parse('$SRC').objects(None, OWL.imports))))")
TMP=$(mktemp --suffix=.ttl)
# the program exits 1 when the written copy lost an axiom or gained more than declarations
if OUT=$("$MM" run -n locx-vowl java -cp "$CP:$T" ProtegeTurtle "$PWD/$SRC" "$TMP" "$IMPORTS" 2>&1); then ok=1; else ok=0; fi
echo "$OUT" | grep -v "^SLF4J\|^WARNING\|StatusLogger\|^Note:" || true
if [ $ok = 0 ]; then echo "[ontology-format] the written copy differs from the original; $SRC left unchanged ($TMP)"; exit 1; fi
mv "$TMP" $SRC
echo "[ontology-format] $SRC: $(wc -l < $SRC) lines"
