# ProteinLocationProvenance (locx)

Provenance-aware protein localization claims from the biomedical literature.

A local large language model reads PubMed abstracts and extracts statements about where human proteins are found in
the cell (nucleus, mitochondrion, plasma membrane, ...). Every claim is grounded to UniProt (protein) and the Gene
Ontology cellular-component branch (location), stored as RDF with its provenance (paper, evidence sentence, authors,
journal, year, extraction run), and compared with curated knowledge from the GO annotation database (GOA). Each
protein-location statement gets a verdict (consistent, refinement, novel, conflicting, uninformative; claims that
state a condition make their own statements, with context-specific refinement, novel and conflict) and a support
count (claims, papers, independent author groups). A Streamlit demo queries the knowledge graph live and shows the
SPARQL behind every page.

Course project for CMPE 58H Social Semantic Web, by Buse Giledereli.

## How it works

1. **Reference graphs.** The official GO, ECO, RO and UniProt core releases are loaded unmodified, one named graph
   each, into Apache Jena Fuseki. GOA human (cellular-component rows) and UniProt human Swiss-Prot are converted to RDF.
2. **Corpus.** Abstracts from Europe PMC in two tiers: *silver* (abstracts GOA curators cited, used to measure recall)
   and *discovery* (localization papers per year). PubTator3 normalizes gene mentions to NCBI GeneIDs, mapped to
   UniProt.
3. **Candidates.** Each abstract gets a list of candidate proteins and candidate locations (a dictionary of GO
   cellular-component names and synonyms).
4. **Extraction.** Gemma 4 31B (Google's 4-bit checkpoint) on vLLM returns JSON constrained by a per-abstract JSON
   schema. **The model never writes an ID**: proteins and locations are enums of the candidates, so it can only pick
   from what grounding offered. It also gives polarity, certainty, source type (own result or background), method,
   organism, conditions, cell type and the evidence sentence.
5. **Validation.** Python checks (is the protein / location in the cited sentence?) and SHACL shapes (structure,
   impossible and too-generic locations). Invalid claims are flagged, not dropped.
6. **Knowledge graph.** A hand-written OWL 2 ontology (`ontology/locx.owl.ttl`) defines claims, assertions, curated
   annotations, contexts, support, verdicts and the activities that produce them (PROV-O). Evidence sentences use
   W3C Web Annotation, papers FaBiO, authors OpenAlex persons. Locations and evidence are individuals typed with
   their GO / ECO class (no punning).
7. **Reasoning.** HermiT checks the ontology (with ECO, UniProt core and GO's cellular-component module); OWL 2 RL
   rules run as SPARQL updates over all data into a separate `inferred` graph.
8. **Support and verdicts.** Claims with the same protein, location and polarity form an assertion; each assertion
   gets its support (papers, independent author groups) and a verdict against GOA using the GO hierarchy, linked to
   the GOA rows and their evidence.
9. **Evaluation and demo.** Recall on the silver tier against GOA (with a co-occurrence baseline and a ceiling),
   precision on a random sample, and the Streamlit demo.

## Repository layout

| Path | What |
|---|---|
| `ontology/` | the locx OWL 2 ontology (hand-maintained source of truth for the code), Protégé catalog, sample |
| `shapes/` | SHACL shapes (gate shapes before loading, quality shapes) |
| `queries/` | every SPARQL query and update the pipeline and demo run (`.rq` select, `.ru` update) |
| `locx/` | the pipeline: `fetch` (APIs), `corpus`, `extract` (candidates, prompt, schema, extraction, validation), `kg` (RDF builders, Fuseki loading), `analysis` (support, verdicts, evaluation, report) |
| `app/` | Streamlit demo (`app/v2.py`) and its data access |
| `scripts/` | service wrappers (Fuseki, vLLM, demo), reasoning, ontology checks, schema figures, Docker export |
| `docker/` | Fuseki configuration; `docker/demo/` is a Docker version of the demo for other machines |
| `config.yaml` | models, ports, named graphs, corpus settings |

## Running it

There are three ways, from quickest to complete. None of the data is in this repository; large files come from our data
release or from the original sources.

| | What you get | Needs |
|---|---|---|
| A. Docker demo | our finished graph and the demo | Docker |
| B. Rebuild the graph from our data | the same graph, rebuilt from the model's raw answers | Linux, micromamba, Java 21 |
| C. From scratch | a new corpus, a new extraction, a new graph | B plus a GPU with about 48 GB |

The release has two files, checked against `scripts/data_release.sha256` when they are downloaded (address:
`data_release` in `config.yaml`).

### A. Docker demo

```bash
make data-demo                       # downloads and unpacks locx_demo.tar.gz into locx_demo/
cd locx_demo && docker compose up --build
```

Then open http://localhost:8501. Details and troubleshooting: `docker/demo/README.md`.

### Setup for B and C

All services bind to `127.0.0.1`; reach them through an SSH tunnel. Copy `.env.example` to `.env` and set
`FUSEKI_ADMIN_PASSWORD` (and `VLLM_API_KEY`, any string, for C). Never commit `.env`. Fuseki takes a 64 GB heap by
default; on a smaller machine start it with, for example, `JVM_ARGS=-Xmx16g make fuseki-up` (reasoning is then slower).

```bash
make env                                      # pipeline env "locx" (Python 3.11)
make fuseki-build && make fuseki-up && make fuseki-smoke
```

### B. Rebuild the graph from our data

The pipeline file holds the source releases we used, the corpus, the candidates, the model's raw answers and the
evaluation judgements, so no GPU and no API requests are needed. Use it to reproduce our numbers: GOA, UniProt and
Cellosaurus only publish their current release, so a fresh download gives newer data.

```bash
make data-pipeline                            # -> data/ and reports/ (stops if this clone already has data)
make kg && make ontology                      # reference graphs and the locx ontology -> Fuseki
make validate                                 # raw answers -> checked claims
```

Continue with "Build the graph" below.

### C. From scratch

```bash
make kg && make ontology                      # downloads GO, GOA, UniProt, ECO, RO, CL, UBERON; loads them
make corpus && make candidates                # Europe PMC + PubTator3, then candidate proteins and locations
make vllm-env && make serve                   # vLLM in its own env, on the GPU set in config.yaml
make extract-dev                              # optional: small dev run for prompt review
make extract                                  # full run (resumable with ARGS="--run-id <run>"); prints the run id
```

`config.yaml` names the runs the later steps read. Set each one as soon as its step has printed it:

```bash
# set extract.main_run to the new run id, then
make validate
make context-texts && make context-classify   # a category for every context text
# set extract.context_class_run, then
make context-ground                           # cell types -> CL, tissues -> UBERON, cell lines -> Cellosaurus
# set extract.context_grounding_run, then
make serve-stop                               # the GPU is no longer needed
```

With one GPU, remove the second address from `llm.endpoints` in `config.yaml`; with two, also run `make serve2`. The
corpus size is set under `corpus` in `config.yaml` (for a small trial, set `discovery_cap: 3000` and
`silver_sample: 1000`).

### Build the graph

```bash
make rdf && make load && make abstracts       # claims, papers (OpenAlex authors) and abstracts
make context-rdf && make context-ground-rdf
make reason ARGS="--graphs papers"            # merges authors that share an ORCID; the support counts use this
make support && make verdicts
make reason && make check-ontology            # all inferences and the consistency checks
make context-goa && make silver-eval && make schema
make webvowl-tools && make webvowl            # the demo's Ontology page
make demo                                     # Streamlit on 127.0.0.1:8501
```

The report numbers come last:

```bash
make precision && make context-eval ARGS=score && make grounding-eval ARGS=score
make report                                   # -> reports/progress_stats.md and the figures
```

They need the evaluation judgements, which belong to our run and are in the pipeline file. After a new extraction, draw
new samples (`make precision-sample`, `make context-eval ARGS=sample`, `make grounding-eval ARGS=sample`) and have them
judged with the rubrics in the pipeline file. `make report` also compares the prompt versions we tried on our
development sample, so for a new run that part has to be removed from `locx/analysis/report.py`.

Every stage is file-based, idempotent and resumable: raw API responses are cached under `data/raw/`, and outputs go
to `data/` and `reports/` (neither is in the repository).

### Making the data release

On a machine that has run the pipeline: `make demo-export && make demo-bundle && make pipeline-bundle`. The two files
go to `data/release/`, their checksums to `scripts/data_release.sha256` (commit it), and the files themselves to the
address in `config.yaml`.

### Data sources

GO and GOA, UniProt, CL, UBERON, ECO, RO, Cellosaurus, OpenAlex, Europe PMC and PubTator3, each under its own licence.
Abstracts remain the property of their authors or publishers.
