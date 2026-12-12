"""Our grounded cell-type and tissue contexts compared with GOA's contexts (annotation extensions) for the same statement.

The comparison itself is in the knowledge graph: verdicts step 4 (queries/verdicts_04_context_links.ru) links a
grounded context to a GOA context of the same statement with locx:goaContextSame, goaContextNarrower or
goaContextBroader, walking the official CL and UBERON releases by is_a and part_of. This script only counts:

  GOA side   assertions whose linked GOA rows have a part_of CL / UBERON context, and how many of them we match
  our side   assertions with a grounded cell type / tissue, how many GOA links at all, and how many we match
  per link   grounded contexts and assertions per link type, and the best link per assertion

  python -m locx.analysis.context_goa     # -> reports/context_goa.json, reports/context_goa_pairs.tsv (review sheet)
"""
import json
from collections import Counter, defaultdict

from locx.config import CFG, QUERIES, REPORTS
from locx.kg import fuseki

OBO = "http://purl.obolibrary.org/obo/"
PART_OF = OBO + "BFO_0000050"
LINKS = ["same", "goa_narrower", "goa_broader"]   # best first


def cell_or_tissue(iri):
    return bool(iri) and (iri.startswith(OBO + "CL_") or iri.startswith(OBO + "UBERON_"))


def short(iri):
    return iri.removeprefix(OBO).replace("_", ":", 1)


def main():
    run_graph = CFG["graphs"]["run_prefix"] + CFG["extract"]["main_run"]
    q = lambda name: (QUERIES / name).read_text().replace("%RUN_GRAPH%", run_graph)

    linked, goa_cell = set(), set()
    for r in fuseki.select(q("context_goa_cell_contexts.rq")):
        linked.add(r["assertion"])
        if r.get("rel") == PART_OF and cell_or_tissue(r.get("term")):
            goa_cell.add(r["assertion"])
    ours = {r["assertion"] for r in fuseki.select(q("context_our_cell_groundings.rq"))}

    rows = fuseki.select(q("context_goa_links.rq"))
    best, contexts, pairs = {}, defaultdict(set), set()
    for r in rows:
        a = r["assertion"]
        contexts[r["link"]].add(r["gc"])
        if a not in best or LINKS.index(r["link"]) < LINKS.index(best[a]):
            best[a] = r["link"]
        pairs.add((a.rsplit("/", 1)[-1], short(r["ourTerm"]), r["ourLabel"], short(r["goaTerm"]), r["goaLabel"],
                   r["link"]))
    matched = set(best)
    both = ours & goa_cell
    result = {
        "run": CFG["extract"]["main_run"], "context_grounding_run": CFG["extract"]["context_grounding_run"],
        "rule": "queries/verdicts_04_context_links.ru",
        "assertions_linked_to_goa": len(linked),
        "goa_side": {
            "assertions_with_goa_cell_or_tissue_context": len(goa_cell),
            "of_which_we_ground_a_cell_or_tissue": len(both),
            "of_which_matched": len(matched),
        },
        "our_side": {
            "assertions_with_grounded_cell_or_tissue": len(ours),
            "of_which_linked_to_goa": len(ours & linked),
            "of_which_goa_has_cell_or_tissue_context": len(both),
            "of_which_matched": len(matched),
        },
        "matched_assertions_by_best_link": {k: sum(1 for v in best.values() if v == k) for k in LINKS},
        "grounded_contexts_by_link": {k: len(contexts[k]) for k in LINKS},
        "grounded_contexts_matched": len(set().union(*contexts.values())) if contexts else 0,
        "distinct_term_pairs": len({p[1:] for p in pairs}),
    }
    (REPORTS / "context_goa.json").write_text(json.dumps(result, indent=1))
    with open(REPORTS / "context_goa_pairs.tsv", "w") as f:
        f.write("assertion\tour_term\tour_label\tgoa_term\tgoa_label\tlink\n")
        f.writelines("\t".join(p) + "\n" for p in sorted(pairs))
    print(json.dumps(result, indent=1))
    print("[context-goa] -> reports/context_goa.json, reports/context_goa_pairs.tsv")


if __name__ == "__main__":
    main()
