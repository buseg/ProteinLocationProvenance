"""Context categories -> graph urn:locx:graph:contexts: for every free-text context of the extraction run, its context
category (locx:contextCategory) and the context classification that assigned it (locx:categorizedBy), plus that
activity with its settings. The context nodes themselves are in the run graph (locx/kg/claims_rdf.py); this graph
only adds to them.

  python -m locx.kg.contexts_rdf build --class-run ID   # data/rdf/contexts.ttl
  python -m locx.kg.contexts_rdf load [--replace]
"""
import argparse
import json

from locx import ontology as O
from locx.config import CFG, DATA, RDF
from locx.extract.context_categories import run_dir, text_id
from locx.io import read_jsonl
from locx.kg import fuseki
from locx.kg.claims_rdf import block, claim_paths, context_texts, integer
from locx.kg.ttl import LOCX, lit

G = CFG["graphs"]
PREFIXES = ("@prefix locx: <http://example.org/locx/> .\n@prefix prov: <http://www.w3.org/ns/prov#> .\n"
            "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .\n")


def iri(path):
    return f"<{LOCX}{path}>"


def build(run_id, class_run):
    d = run_dir(run_id) / class_run
    meta = json.loads((d / "run.json").read_text())
    if meta.get("dev"):
        raise SystemExit(f"[contexts] {class_run} is a dev run ({meta['dev']} texts); build from a full run")
    cat = {r["id"]: r["category"] for r in read_jsonl(d / "categories.jsonl")}
    act = iri(f"contextClassification/{class_run}")
    agent = iri(f"agent/{meta['served_name']}")
    n_ctx, missing = 0, 0
    with open(RDF / "contexts.ttl", "w") as f:
        f.write(PREFIXES + "\n")
        f.write(block(act, [("a", "locx:ContextClassification"), ("rdfs:label", lit(f"context classification {class_run}")),
                            ("prov:wasAssociatedWith", agent),
                            ("prov:used", f"<{G['run_prefix']}{run_id}>"),
                            ("prov:startedAtTime", f'"{meta["started"]}"^^xsd:dateTime'),
                            ("prov:endedAtTime", f'"{meta["finished"]}"^^xsd:dateTime'),
                            ("locx:promptVersion", lit(meta["prompt_version"])),
                            ("locx:promptSha256", lit(meta["prompt_sha256"])),
                            ("locx:schemaVersion", lit(meta["schema_version"])),
                            ("locx:temperature", f'"{meta["temperature"]}"^^xsd:decimal'),
                            ("locx:maxTokens", integer(meta["max_tokens"])),
                            ("locx:inputSha256", lit(meta["input_sha256"]))]))
        for cl, path in claim_paths(run_id, read_jsonl(DATA / "runs" / run_id / "claims_final.jsonl")):
            for n, kind, t in context_texts(cl):
                c = cat.get(text_id(kind, t))
                if c is None:
                    missing += 1
                    continue
                f.write(block(iri(f"{path}/context{n}"), [("locx:contextCategory", O.ttl("ContextCategory", c)),
                                                          ("locx:categorizedBy", act)]))
                n_ctx += 1
    print(f"[contexts] {n_ctx} contexts categorized, {missing} without a category -> {RDF / 'contexts.ttl'}")
    if missing:
        raise SystemExit("[contexts] some contexts have no category: finish or resume the classification run")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["build", "load"])
    ap.add_argument("--run-id", default=CFG["extract"]["main_run"])
    ap.add_argument("--class-run", default=CFG["extract"].get("context_class_run"))
    ap.add_argument("--replace", action="store_true")
    a = ap.parse_args()
    if a.step == "build":
        build(a.run_id, a.class_run)
    else:
        n = fuseki.load(G["contexts"], RDF / "contexts.ttl", a.replace)
        print(f"[contexts] {G['contexts']}: {n} triples")


if __name__ == "__main__":
    main()
