# One target per pipeline stage. Services run without Docker (Fuseki from the Apache distribution, vLLM from pip).
SHELL := /bin/bash
MM    ?= $(HOME)/.local/bin/micromamba
# output folders (not in git), created on a fresh clone
$(shell mkdir -p data/interim data/rdf data/runs reports logs)
GPU   := $(shell sed -n 's/^ *gpu: *\([0-9]*\).*/\1/p' config.yaml)

.PHONY: env kg kg-anatomy corpus candidates fuseki-build fuseki-up fuseki-down fuseki-status fuseki-smoke fuseki-backup vllm-env serve serve-stop serve-smoke serve2 serve2-stop serve2-smoke extract-dev extract validate rdf load verdicts silver-eval precision-sample precision report demo demo-stop demo-check demo-export demo-bundle webvowl-tools webvowl ontology-format abstracts schema ontology reason check-ontology support context-texts context-classify context-rdf context-ground context-ground-rdf context-eval grounding-eval context-goa pipeline-bundle data-demo data-pipeline

## M0 — pipeline env (micromamba, conda-forge only)
env:
	if $(MM) env list | awk '{print $$1}' | grep -qx locx; then $(MM) update -y -n locx --override-channels -f env.yml; \
	else $(MM) create -y -n locx --override-channels -f env.yml; fi

## M0b — Fuseki (Java distribution)
fuseki-build:  ; ./scripts/fuseki.sh build
fuseki-up:     ; ./scripts/fuseki.sh up
fuseki-down:   ; ./scripts/fuseki.sh down
fuseki-status: ; ./scripts/fuseki.sh status
fuseki-smoke:  ; ./scripts/fuseki_smoke.sh
fuseki-backup:
	set -a; . ./.env; set +a; curl -sS -K- -X POST 'http://localhost:3030/$$/backup/locx' <<< "user = \"admin:$$FUSEKI_ADMIN_PASSWORD\""; echo

## M1 — vLLM (pip, env "vllm", GPU from config.yaml)
vllm-env: ; ./scripts/setup_vllm_env.sh
serve:    ; GPU=$(GPU) ./scripts/serve_vllm.sh start
serve-stop: ; ./scripts/serve_vllm.sh stop
serve-smoke: ; ./scripts/serve_vllm.sh smoke
GPU2  := $(shell sed -n 's/^ *second_gpu: *\([0-9]*\).*/\1/p' config.yaml)
serve2:       ; GPU=$(GPU2) PORT=8001 ./scripts/serve_vllm.sh start
serve2-stop:  ; PORT=8001 ./scripts/serve_vllm.sh stop
serve2-smoke: ; PORT=8001 ./scripts/serve_vllm.sh smoke

## M2 — reference graphs (GO CC, GOA human, UniProt human) -> Fuseki
PY := $(MM) run -n locx python -u
kg: ; $(PY) -m locx.kg.build $(ARGS)
kg-anatomy: ; $(PY) -m locx.kg.build --only cl,uberon   # official CL + UBERON releases (cell-type / tissue hierarchies) only

## M3 — corpus tiers + Europe PMC metadata + PubTator text/genes
corpus: ; $(PY) -m locx.corpus

## M4 — sentences, protein + location candidates (with the synonym layer), prefilter
candidates: ; $(PY) -m locx.extract.candidates --synonyms $(ARGS)

## M5 — extraction (vLLM must be up: make serve)
extract-dev: ; $(PY) -m locx.extract.run --tiers dev $(ARGS) && $(PY) -m locx.extract.samples
extract:     ; $(PY) -m locx.extract.run --tiers silver,discovery $(ARGS)

## M6 — validation (Python part; V5/V6 are SHACL shapes in M7)
validate: ; $(PY) -m locx.extract.validate $(ARGS)

## M7 — claims to RDF + SHACL (quality flags, gate), then load into Fuseki
rdf:  ; $(PY) -m locx.kg.claims_rdf build $(ARGS)
load: ; $(PY) -m locx.kg.claims_rdf load $(ARGS)
abstracts: ; $(PY) -m locx.kg.abstracts_rdf build && $(PY) -m locx.kg.abstracts_rdf load   # text for the demo's abstract view

## Context categories: one category per distinct free-text context (vLLM must be up), then graph contexts
context-texts:    ; $(PY) -m locx.extract.context_categories texts $(ARGS)
context-classify: ; $(PY) -m locx.extract.context_categories classify $(ARGS)   # --dev 200 for a review sheet
context-rdf:      ; $(PY) -m locx.kg.contexts_rdf build $(if $(CLASS_RUN),--class-run $(CLASS_RUN)) && $(PY) -m locx.kg.contexts_rdf load $(ARGS)
context-ground:   ; $(PY) -m locx.extract.context_grounding candidates && $(PY) -m locx.extract.context_grounding choose $(ARGS)   # vLLM must be up
context-ground-rdf: ; $(PY) -m locx.kg.context_groundings_rdf build && $(PY) -m locx.kg.context_groundings_rdf load $(ARGS)
context-eval:     ; $(PY) -m locx.analysis.context_eval $(ARGS)   # sample | score
grounding-eval:   ; $(PY) -m locx.analysis.grounding_eval $(ARGS)   # sample | score
context-goa:      ; $(PY) -m locx.analysis.context_goa   # our grounded cell types / tissues vs GOA context parts

## Ontology (hand-maintained ontology/locx.owl.ttl is the source of truth)
ontology: ; $(PY) -c "from locx.kg import fuseki; from locx import ontology as O; from locx.config import CFG; fuseki.load(CFG['graphs']['ontology'], O.PATH, replace=True)"   # load it as graph urn:locx:graph:ontology
reason:   ; $(PY) scripts/reason.py $(ARGS)          # OWL 2 RL inferences -> graph inferred + consistency checks (reports/reasoning.json)
check-ontology: ; $(PY) scripts/check_ontology.py $(ARGS)   # data vs ontology, outside IDs, HermiT, Protégé sample (reports/ontology.json)

## M8 — support (author groups, counts) and verdicts against GOA, each its own PROV activity
support:  ; $(PY) -m locx.analysis.support $(ARGS)
verdicts: ; $(PY) -m locx.analysis.verdicts $(ARGS)

## M9 — evaluation (silver recall, precision sheet)
silver-eval: ; $(PY) -m locx.analysis.silver_eval $(ARGS)
precision-sample: ; $(PY) -m locx.analysis.precision sample $(ARGS)
precision:        ; $(PY) -m locx.analysis.precision score

## M10 — report numbers + figures
report: ; $(PY) -m locx.analysis.report $(ARGS)
schema: ; $(PY) scripts/kg_schema.py && $(PY) scripts/kg_schema_fig.py   # KG classes/fields -> reports/kg_schema.*, fig_kg_*

## M11 — Streamlit demo on 127.0.0.1:8501 (laptop: ssh -L 8502:localhost:8501 ...)
demo:       ; ./scripts/demo.sh start
demo-stop:  ; ./scripts/demo.sh stop
demo-check: ; $(PY) app/check_demo.py
demo-export: ; $(PY) scripts/demo_export.py      # graphs -> data/demo_export (for Docker, docker/demo/README.md)
demo-bundle: ; ./scripts/demo_bundle.sh           # one tar.gz with code + export for another machine
pipeline-bundle: ; ./scripts/pipeline_bundle.sh   # one tar.gz with pipeline inputs + model outputs (rebuild without GPU)
data-demo:     ; ./scripts/download_data.sh demo      # download our finished graph + demo
data-pipeline: ; ./scripts/download_data.sh pipeline  # download our pipeline inputs + model outputs into data/
webvowl-tools: ; ./scripts/build_webvowl_tools.sh   # OWL2VOWL + WebVOWL from source (once)
webvowl:    ; $(PY) scripts/webvowl.py              # ontology -> data/webvowl/locx_webvowl.html (demo Ontology page)
ontology-format: ; ./scripts/ontology_format.sh       # re-save ontology/locx.owl.ttl the way Protege saves it (after every edit)
