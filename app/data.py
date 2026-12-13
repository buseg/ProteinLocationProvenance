"""Data access for the demo: every function runs one query from queries/ against Fuseki (read-only) and
returns (rows, sparql). Parameters are validated before they are put into a query, so user input can
never change the query (no SPARQL injection)."""
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from locx.config import CFG, QUERIES  # noqa: E402
from locx.kg import fuseki  # noqa: E402
from locx.kg.ttl import NAMESPACES  # noqa: E402

LOCX = "http://example.org/locx/"
RUN_ID = CFG["extract"]["main_run"]
RUN_GRAPH = CFG["graphs"]["run_prefix"] + RUN_ID
# outcomes in display order (locx/analysis/verdicts.py); the context-specific ones only for context-dependent assertions
VERDICTS = ["Consistent", "Refinement", "ContextSpecificRefinement", "Novel", "ContextSpecificNovel", "Controversial",
            "Conflicting", "ContextSpecificConflict", "Uninformative", "Error"]
VLABEL = {"ContextSpecificRefinement": "Context-specific refinement", "ContextSpecificNovel": "Context-specific novel",
          "ContextSpecificConflict": "Context-specific conflict"}   # display names of the outcomes
# whether an assertion's claims state a condition: key suffix -> context-dependent, and a short name
KINDS = {"": False, "_context": True}
KIND_NAME = {False: "no context", True: "with context"}
ACC = re.compile(r"^[A-Z0-9]{6,10}$")
AKEY = re.compile(r"^([A-Z0-9]{6,10}_GO_\d{7})_(present|absent)(_context)?$")
FLAGS = {"protein_not_in_sentence", "location_not_in_sentence", "other_ungrounded", "impossible_location",
         "protein_coref", "location_coref", "other_grounded_exact", "other_grounded_fuzzy", "other_ambiguous",
         "too_generic"}


def sparql(name: str, **params) -> str:
    text = (QUERIES / name).read_text().replace("%RUN_GRAPH%", RUN_GRAPH)
    for k, v in params.items():
        text = text.replace(f"%{k}%", v)
    return text


def run(name: str, **params):
    q = sparql(name, **params)
    t = time.time()
    res = fuseki.query(q)
    rows = [{k: v["value"] for k, v in b.items()} for b in res["results"]["bindings"]]
    return rows, q, time.time() - t


def local(iri: str) -> str:
    return iri.rsplit("/", 1)[-1]


def curie(iri: str) -> str:
    """Short form of a term IRI: OBO terms as CL:0000540, others by their last path segment."""
    if iri.startswith("http://purl.obolibrary.org/obo/"):
        return local(iri).replace("_", ":", 1)
    return local(iri.rstrip("/"))


def protein_iri(acc: str) -> str:
    if not ACC.match(acc or ""):
        raise ValueError(f"not a UniProt accession: {acc!r}")
    return f"http://purl.uniprot.org/uniprot/{acc}"


def assertion_iri(key: str) -> str:
    if not AKEY.match(key or ""):
        raise ValueError(f"not an assertion key: {key!r}")
    return f"{LOCX}assertion/{key}"


def split_key(key: str):
    """(protein_GO stem, polarity, kind suffix) of an assertion key."""
    m = AKEY.match(key or "")
    if not m:
        raise ValueError(f"not an assertion key: {key!r}")
    return m.group(1), m.group(2), m.group(3) or ""


def opposite(key: str) -> str:
    """The same statement with the other polarity, with or without context as this one."""
    stem, pol, kind = split_key(key)
    return f"{stem}_{'absent' if pol == 'present' else 'present'}{kind}"


def kind_of(key: str) -> str:
    return KIND_NAME[KINDS[split_key(key)[2]]]


def assertion_family(key):
    """Every variant of the statement (both polarities, with and without context) that exists, with verdict and counts."""
    stem = split_key(key)[0]
    iris = " ".join(f"<{assertion_iri(f'{stem}_{p}{k}')}>" for p in ("present", "absent") for k in KINDS)
    return run("demo_assertion_family.rq", ASSERTIONS=iris)


# --- one function per panel ------------------------------------------------------------------------
def graph_sizes():
    return run("demo_graph_sizes.rq")


def run_info():
    return run("demo_run.rq")


def run_counts():
    return run("demo_run_counts.rq")


def verdict_distribution():
    return run("verdict_distribution.rq")


def proteins():
    return run("demo_proteins.rq")


def protein_literature(acc):
    return run("demo_protein_literature.rq", PROTEIN=protein_iri(acc))


def protein_goa(acc):
    return run("demo_protein_goa.rq", PROTEIN=protein_iri(acc))


def assertion(key):
    return run("demo_assertion.rq", ASSERTION=assertion_iri(key))


def assertion_mentions(key):
    return run("demo_assertion_mentions.rq", ASSERTION=assertion_iri(key))


def assertion_authors(key):
    return run("demo_assertion_authors.rq", ASSERTION=assertion_iri(key))


def assertion_goa(key):
    return run("demo_assertion_goa.rq", ASSERTION=assertion_iri(key))


def curation_gaps(min_groups: int = 2):
    """The reasoner's curation-gap candidates (at least two groups by definition); min_groups filters further (v1 app)."""
    n = int(min_groups)
    if not 1 <= n <= 1000:
        raise ValueError("min_groups out of range")
    rows, q, s = run("demo_curation_gaps.rq")
    return [r for r in rows if int(r["nGroups"]) >= n], q, s


def conflicts():
    return run("demo_conflicts.rq")




def error_flags():
    return run("demo_error_flags.rq")


def errors(flag: str):
    if flag not in FLAGS:
        raise ValueError(f"unknown flag {flag!r}")
    return run("demo_errors.rq", FLAG=flag)


GO = re.compile(r"^http://purl\.obolibrary\.org/obo/GO_\d{7}$")


def go_parents(terms):
    terms = sorted(set(terms))
    if not terms:
        return [], "", 0.0
    if not all(GO.match(t) for t in terms):
        raise ValueError("not a GO term IRI")
    return run("demo_go_parents.rq", TERMS=" ".join(f"<{t}>" for t in terms))


def neighborhood_papers(acc):
    return run("demo_neighborhood_papers.rq", PROTEIN=protein_iri(acc))


def manifest_sizes():
    """Triples per named graph as counted live by the loader at load time (data/rdf/loaded.json)."""
    import json
    from locx.config import RDF
    m = json.loads((RDF / "loaded.json").read_text())
    return [{"graph": g, "triples": str(e["triples"]), "loaded_at": e.get("loaded_at", "")} for g, e in m.items()]


# --- v2 demo (Home / Protein / Provenance / Quality) --------------------------------------------------
def assertions_all():
    return run("demo_assertions_all.rq")


def corpus_size():
    return run("demo_corpus_size.rq")


def slims(terms):
    """{GO IRI: sorted goslim_agr labels above it} (empty list = no slim term above it)."""
    terms = sorted(set(terms))
    if not terms:
        return {}, "", 0.0
    if not all(GO.match(t) for t in terms):
        raise ValueError("not a GO term IRI")
    rows, q, s = run("demo_slims.rq", TERMS=" ".join(f"<{t}>" for t in terms))
    out = {t: [] for t in terms}
    for r in rows:
        out[r["term"]].append(r["slimLabel"])
    return {t: sorted(set(v)) for t, v in out.items()}, q, s


def protein_years(acc):
    return run("demo_protein_years.rq", PROTEIN=protein_iri(acc))


def provenance_goa(key):
    return run("demo_provenance_goa.rq", ASSERTION=assertion_iri(key))


def provenance_authors(key):
    return run("demo_provenance_authors.rq", ASSERTION=assertion_iri(key))


def report(name):
    """A JSON report written by the pipeline under reports/ (None if missing)."""
    import json
    from locx.config import REPORTS
    if not re.match(r"^[a-z0-9_]+$", name):
        raise ValueError("bad report name")
    p = REPORTS / f"{name}.json"
    return json.loads(p.read_text()) if p.exists() else None


def protein_mentions(acc):
    return run("demo_protein_mentions.rq", PROTEIN=protein_iri(acc))


def protein_authors(acc):
    return run("demo_protein_authors.rq", PROTEIN=protein_iri(acc))


PMID = re.compile(r"^\d{1,9}$")


def abstract(pmid):
    """Full text the LLM read for one paper (abstracts graph)."""
    if not PMID.match(str(pmid)):
        raise ValueError(f"not a PMID: {pmid!r}")
    return run("demo_abstract.rq", PAPER=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}")


# Schema page: look up any IRI. Only plain IRI characters are allowed, so the input cannot break out of <...>.
IRI_OK = re.compile(r"^https?://[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+$")
PREFIXES = {p + ":": ns for p, ns in NAMESPACES.items()}


def expand(name: str) -> str:
    """'uniprot:P04637' or a full IRI -> full IRI; raises ValueError for anything else."""
    name = (name or "").strip().strip("<>")
    for p, ns in PREFIXES.items():
        if name.startswith(p):
            name = ns + name[len(p):]
            break
    if not IRI_OK.match(name) or ">" in name:
        raise ValueError(f"not an IRI: {name!r}")
    return name


def compact(iri: str) -> str:
    for p, ns in PREFIXES.items():
        if iri.startswith(ns):
            return p + iri[len(ns):]
    return iri


def iri_out(name: str):
    return run("demo_iri_out.rq", IRI=expand(name))


def iri_in(name: str):
    return run("demo_iri_in.rq", IRI=expand(name))
