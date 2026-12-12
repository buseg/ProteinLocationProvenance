"""Grounded contexts -> graph urn:locx:graph:context-groundings: for every free-text context whose words were linked to
ontology terms (locx/extract/context_grounding.py), one locx:GroundedContext per term, reached by locx:groundedAs; each
holds one context part (relation part of, term = the CL, UBERON or Cellosaurus IRI), like a context part of a GOA
annotation extension. Exact matches and the model's choices both count; the grounding is its own activity.

  python -m locx.kg.context_groundings_rdf build   # data/rdf/context_groundings.ttl
  python -m locx.kg.context_groundings_rdf load [--replace]
"""
import argparse
import json
import re

from locx import ontology as O
from locx.config import CFG, DATA, RDF
from locx.extract.context_categories import text_id
from locx.extract.context_grounding import OBO, SOURCES, out_dir
from locx.io import read_jsonl
from locx.kg import fuseki
from locx.kg.claims_rdf import block, claim_paths, context_texts
from locx.kg.ttl import LOCX, lit

G = CFG["graphs"]
PART_OF = "<http://purl.obolibrary.org/obo/BFO_0000050>"
PREFIXES = ("@prefix locx: <http://example.org/locx/> .\n@prefix prov: <http://www.w3.org/ns/prov#> .\n"
            "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .\n")


def iri(path):
    return f"<{LOCX}{path}>"


def term_iri(ontology, tid):
    pattern = next(p for o, _, _, p in SOURCES.values() if o == ontology)
    return "<" + pattern.format(tid.split(":", 1)[1] if ":" in tid else tid.split("_", 1)[1]) + ">"


def releases():
    """Version line of each dictionary file (data-version in the OBO header)."""
    out = {}
    for ontology, fname, _, _ in SOURCES.values():
        with open(OBO / fname) as f:
            head = "".join(next(f) for _ in range(5))
        m = re.search(r"data-version:\s*(\S+)", head)
        out[ontology] = m.group(1) if m else "?"
    return out


def groundings(run_id, grounding_run):
    """text id -> (ontology, [term ids], method token)."""
    cands = {r["id"]: r for r in read_jsonl(out_dir(run_id) / "candidates.jsonl")}
    out = {i: (r["ontology"], [r["candidates"][0]["term"]], "exact") for i, r in cands.items() if r["decision"] == "exact"}
    last = {r["id"]: r for r in read_jsonl(out_dir(run_id) / grounding_run / "raw.jsonl")}
    missing = [i for i, r in cands.items() if r["decision"] == "model" and last.get(i, {}).get("status") != "ok"]
    if missing:
        raise SystemExit(f"[groundings] {len(missing)} texts without a model answer in {grounding_run}")
    for i, r in last.items():
        terms = [cands[i]["candidates"][int(c[1:]) - 1]["term"] for c in r["choices"]]
        if terms:
            out[i] = (cands[i]["ontology"], terms, "candidate_choice")
    return out


def build(run_id, grounding_run):
    d = out_dir(run_id) / grounding_run
    meta = json.loads((d / "run.json").read_text())
    if meta.get("dev"):
        raise SystemExit(f"[groundings] {grounding_run} is a dev run")
    gr = groundings(run_id, grounding_run)
    generic = set(O.annotated("tooGeneric"))   # e.g. CL cell, UBERON tissue: not grounded to (locx:tooGeneric in the ontology)
    dropped = 0
    rel = releases()
    act = iri(f"contextGrounding/{grounding_run}")
    n_ctx = n_g = 0
    with open(RDF / "context_groundings.ttl", "w") as f:
        f.write(PREFIXES + "\n")
        f.write(block(act, [("a", "locx:ContextGrounding"), ("rdfs:label", lit(f"context grounding {grounding_run}")),
                            ("rdfs:comment", lit("Dictionaries: " + ", ".join(f"{o} {v}" for o, v in rel.items())
                                                 + "; context categories from " + CFG["extract"]["context_class_run"])),
                            ("prov:wasAssociatedWith", iri(f"agent/{meta['served_name']}")),
                            ("prov:used", f"<{G['run_prefix']}{run_id}>"),
                            ("prov:startedAtTime", f'"{meta["started"]}"^^xsd:dateTime'),
                            ("prov:endedAtTime", f'"{meta["finished"]}"^^xsd:dateTime'),
                            ("locx:promptVersion", lit(meta["prompt_version"])),
                            ("locx:promptSha256", lit(meta["prompt_sha256"])),
                            ("locx:temperature", f'"{meta["temperature"]}"^^xsd:decimal'),
                            ("locx:inputSha256", lit(meta["input_sha256"]))]))
        for cl, path in claim_paths(run_id, read_jsonl(DATA / "runs" / run_id / "claims_final.jsonl")):
            for n, kind, t in context_texts(cl):
                g = gr.get(text_id(kind, t))
                if not g:
                    continue
                ontology, terms, method = g
                kept = [tid for tid in terms if term_iri(ontology, tid).strip("<>") not in generic]
                dropped += len(terms) - len(kept)
                terms = kept
                if not terms:
                    continue
                ctx = iri(f"{path}/context{n}")
                n_ctx += 1
                for k, tid in enumerate(terms, 1):
                    gc = iri(f"{path}/context{n}/grounded{k}")
                    part = iri(f"{path}/context{n}/grounded{k}/part")
                    f.write(block(ctx, [("locx:groundedAs", gc)]))
                    f.write(block(gc, [("a", "locx:GroundedContext"), ("locx:contextPart", part),
                                       ("locx:contextGroundingMethod", O.ttl("GroundingMethod", method)),
                                       ("prov:wasGeneratedBy", act)]))
                    f.write(block(part, [("a", "locx:ContextPart"), ("locx:contextRelation", PART_OF),
                                         ("locx:contextTerm", term_iri(ontology, tid))]))
                    n_g += 1
    print(f"[groundings] {len(gr)} grounded texts -> {n_ctx} free-text contexts, {n_g} grounded contexts "
          f"({dropped} groundings to too-generic terms left out) -> {RDF / 'context_groundings.ttl'}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["build", "load"])
    ap.add_argument("--run-id", default=CFG["extract"]["main_run"])
    ap.add_argument("--run", default=CFG["extract"].get("context_grounding_run"))
    ap.add_argument("--replace", action="store_true")
    a = ap.parse_args()
    if a.step == "build":
        build(a.run_id, a.run)
    else:
        n = fuseki.load(G["context_groundings"], RDF / "context_groundings.ttl", a.replace)
        print(f"[groundings] {G['context_groundings']}: {n} triples")


if __name__ == "__main__":
    main()
