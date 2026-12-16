#!/usr/bin/env bash
# Pack the pipeline's inputs and model outputs into one file, so the knowledge graph can be rebuilt on another machine
# without a GPU and without the API downloads (README, "Rebuild the graph from our data"):
#   the source releases (GO, GOA, UniProt, ECO, RO, CL, UBERON, Cellosaurus, OpenAlex), the corpus and its candidates,
#   the raw model answers (extraction, context categories, context grounding) and the evaluation judgements.
# Everything derived from these (validated claims, RDF, support, verdicts, inferences) is rebuilt by the make targets.
# Affiliation text is left out: the pipeline does not read it (institutions come as ROR IDs) and it holds author e-mails.
# Never includes .env, logs or the per-paper API caches (papers.jsonl holds what the pipeline reads from them).
set -euo pipefail
cd "$(dirname "$0")/.."
OUT=${1:-data/release/locx_pipeline_data.tar.gz}
cfg() { sed -n "s/^ *$1: *\([^ #]*\).*/\1/p" config.yaml | head -1; }
RUN=$(cfg main_run); CLASS=$(cfg context_class_run); GROUND=$(cfg context_grounding_run)
R=data/runs/$RUN; C=data/contexts/$RUN
INPUT=$(sed -n 's/^ *"input": "\(.*\)",*$/\1/p' "$R/run.json")     # the candidates file the run read
cmp -s "$INPUT" data/interim/candidates.jsonl || { echo "[bundle] $INPUT is not data/interim/candidates.jsonl"; exit 1; }
mkdir -p "$(dirname "$OUT")"
STAGE=$(mktemp -d -p "$(dirname "$OUT")"); trap 'rm -rf "$STAGE"' EXIT
mkdir -p "$STAGE/data/interim" "$STAGE/data/raw/openalex"
[[ $INPUT == data/interim/candidates.jsonl ]] || ln -s candidates.jsonl "$STAGE/$INPUT"
python3 - "$STAGE" <<'PY'
import json, sys
from pathlib import Path
stage = Path(sys.argv[1])
with open("data/interim/papers.jsonl") as f, open(stage / "data/interim/papers.jsonl", "w") as out:
    for line in f:
        p = json.loads(line)
        for a in p["authors"]:
            a["affiliations"] = []
        out.write(json.dumps(p, ensure_ascii=False) + "\n")
for path in Path("data/raw/openalex").glob("works_*.json"):
    d = json.loads(path.read_text())
    for w in d["results"]:
        for a in w.get("authorships") or []:
            for k in ("raw_affiliation_strings", "affiliations"):
                a.pop(k, None)
    (stage / path).write_text(json.dumps(d))
PY
FILES=(
  data/raw/go/go-basic.obo data/raw/goa/goa_human.gaf.gz data/raw/go_metadata
  data/raw/uniprot data/raw/uniprot_rdf data/raw/uniprot_core data/raw/uniprot_locations
  data/raw/obo/{go-basic_2026-07-26,eco_2026-07-10,ro_2026-09-04,cl-basic_2026-11-13,uberon-basic_2026-11-05}.owl
  data/raw/obo/{cl-basic,uberon-basic,cellosaurus}_fetched-2026-12-11.obo data/raw/obo/ols_*.json
  data/interim/{candidates.jsonl,corpus_meta.json,epmc_records.json}
  "$R"/raw.jsonl data/runs/*/run.json       # the other runs only as logs (the report counts their GPU hours)
  "$C/$CLASS"/{categories.jsonl,raw.jsonl,run.json} "$C"/texts.jsonl
  "$C/grounding"/{candidates.jsonl,candidates_stats.json} "$C/grounding/$GROUND"/{raw.jsonl,run.json}
  # evaluation: samples, rubrics and judgements (made by hand or by a judge, so no make target can rebuild them)
  reports/{precision_sample.csv,precision_second_judge.csv,precision_rubric.md,worked_examples_notes.json}
  reports/{context_eval,context_eval_rubric.md,grounding_eval,grounding_eval_rubric.md,precision_mvp/precision.json}
  # statistics of the steps this package replaces (read by make report)
  reports/{corpus_stats,candidates_stats,synonym_stats,"extract_$RUN"}.json
  reports/prompt_eval_{gemma4-31b_20261116-{1636,1645,1649,1651},"$RUN"}.json
)
tar cf "$STAGE/out.tar" "${FILES[@]}"
tar rf "$STAGE/out.tar" -C "$STAGE" data
gzip -c "$STAGE/out.tar" > "$OUT.part" && mv "$OUT.part" "$OUT"
./scripts/data_checksums.sh "$OUT"
echo "[bundle] $OUT ($(( $(stat -c %s "$OUT") / 1000000 )) MB)"
