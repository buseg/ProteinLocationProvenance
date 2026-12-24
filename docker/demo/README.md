# locx demo in Docker

Runs the locx demo (Streamlit, `app/v2.py`) and its knowledge graph (Apache Jena Fuseki 6.2.0) on any
machine with Docker. It needs no GPU and no network access to the GPU server. The extraction pipeline
itself (vLLM, Gemma 4) is not included; the graph is the finished result of run `gemma4-31b_20261117-0709`.

## What you need

- Docker with Compose v2 (Docker Desktop on macOS/Windows, or Docker Engine on Linux)
- about 16 GB free disk (images ~1 GB, bundle 0.4 GB, database ~13 GB) and 6 GB RAM for Docker
- the bundle `locx_demo.tar.gz`: `make data-demo` in a clone of the repository downloads, checks and unpacks it

## Run it

```bash
tar xzf locx_demo.tar.gz
cd locx_demo
docker compose up --build
```

- **First start:** Fuseki loads the 19 named graphs listed in `graphs.tsv` (about 36 million triples) into its database and checks
  the triple counts. This takes a few minutes (about 4 on the GPU server), after which the log says
  `loaded and checked`.
  The demo container starts once Fuseki is ready. Later starts take seconds.
- Open **http://localhost:8501** for the demo.
- Fuseki's own query page is at http://localhost:3030 (read-only; dataset `locx`).
- The first visit to Home and Explore takes a few seconds (the all-assertions table is fetched once,
  then cached).

Stop with `Ctrl-C` or `docker compose down`. The database stays in the Docker volume `locx-demo_fuseki-db`.
To start from scratch, for example after an interrupted first load: `docker compose down -v`.

## Troubleshooting

| Problem | Fix |
|---|---|
| Port 8501 or 3030 in use | change the left number in `ports:` in `compose.yaml`, e.g. `"127.0.0.1:8601:8501"` |
| Fuseki stops during the first load (out of memory) | give Docker more memory, or `FUSEKI_JVM_ARGS=-Xmx2g docker compose up` |
| "holds an unfinished load" | `docker compose down -v`, then `docker compose up` |
| "loaded counts differ from graphs.tsv" | the export is incomplete; copy the bundle again |

## What is inside

| Path | What |
|---|---|
| `compose.yaml` | two services: `fuseki` and `demo`; both ports bound to localhost only |
| `docker/demo/Dockerfile.fuseki` | Fuseki 6.2.0 on Java 21 (release tarball checked by sha256) |
| `docker/demo/fuseki-config.ttl` | read-only dataset: `/locx/sparql`, `/locx/query`, `/locx/get`; no update endpoints |
| `docker/demo/fuseki-entrypoint.sh` | first start: load + count check; admin endpoints locked with a random password |
| `docker/demo/Dockerfile.app` | Python 3.11 + Streamlit with the demo's code, SPARQL queries and the result files it shows |
| `data/webvowl/`, `data/raw/obo/` | the interactive ontology page; the ECO release (GO evidence codes in the claim view) |
| `data/demo_export/` | the graphs as gzipped N-Quads, one file per graph, and `graphs.tsv` (graph, file, triples) |

## Offline / USB copy (target machine without internet)

`scripts/usb_bundle.sh`, run on any machine with Docker (clone the repository, `make data-demo`, then
`./scripts/usb_bundle.sh`), builds both images, loads the database into the Fuseki image at build time
(`docker/demo/Dockerfile.usb`) and writes a self-contained folder `locx_usb/` (~15 GB): the saved
images, `compose.yaml`, `start.sh` / `start.bat` and a README for the recipient. Copy the folder to an
exFAT or NTFS stick (FAT32 cannot hold a file over 4 GB). The receiving machine needs only Docker:
`sh start.sh` loads the images once and starts the demo; nothing is downloaded, nothing is built and
the database is already loaded. The images run on the CPU family they were built on (Intel/AMD vs
Apple Silicon); `LOCX_USB_PLATFORM=linux/amd64` cross-builds, slowly, under emulation.

## Making a new bundle (on the server)

```bash
make demo-export   # reads the graphs from the server's Fuseki (read-only) -> data/demo_export/
make demo-bundle   # -> data/release/locx_demo.tar.gz, checksum in scripts/data_release.sha256
```

Re-run both after the graphs change (new run, `make verdicts`, …).
