"""Context grounding (pass B): link free-text contexts to ontology terms, without the model writing an identifier.

Distinct context texts of three context categories (from the active context classification) are grounded:
  cell type        -> Cell Ontology (CL)          http://purl.obolibrary.org/obo/CL_...
  tissue or organ  -> UBERON                      http://purl.obolibrary.org/obo/UBERON_...
  cell line        -> Cellosaurus                 https://www.cellosaurus.org/CVCL_...

  python -m locx.extract.context_grounding candidates     # steps 1-4 (CPU) -> data/contexts/<run>/grounding/
  python -m locx.extract.context_grounding choose [--dev 100]   # model step (vLLM must be up)

1. Dictionaries from the cached OBO releases (data/raw/obo/): CL and UBERON terms with their own prefix, not obsolete,
   label + EXACT + RELATED synonyms; every Cellosaurus line, name + synonyms, with species, kind, disease and whether
   Cellosaurus marks it as problematic (shown to the model).
2. Normalization, the same for dictionary strings and texts: lower case, one dash and quote form, single spaces,
   trimmed punctuation; CL / UBERON texts also try singular forms (locx/extract/validate.py keys); Cellosaurus keys keep
   only letters and digits and drop a trailing "cells", "cell line(s)" or "cell".
3. Candidates per text: exact match of the whole text; exact matches of its parts (split at and , ; / ( ) +); terms all
   of whose words occur in the text (contained: "human fibroblasts" -> fibroblast; for Cellosaurus only names that look
   like codes, e.g. "THP-1 macrophages" -> THP-1), more words ranked first; for CL / UBERON also terms that contain
   every word of the text with at most 3 extra ("skeletal muscle" -> skeletal muscle tissue); fuzzy matches (rapidfuzz; words for CL /
   UBERON, characters for Cellosaurus) above a threshold. At most 10 terms: exact, part, contained, fuzzy.
4. A single exact match of the whole text by a label or an EXACT synonym is accepted as it is (method exact); anything
   else with candidates goes to the model (a RELATED synonym alone is not enough); no candidates = no match.
"""
import argparse
import asyncio
import hashlib
import json
import random
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from rapidfuzz import fuzz, process

from locx.config import CFG, DATA
from locx.extract.context_categories import run_dir
from locx.extract.validate import keys as singulars
from locx.io import download, read_jsonl

OBO = DATA / "raw" / "obo"
SOURCES = {   # context category -> (ontology, OBO file, id prefix, IRI pattern)
    "cell_type": ("CL", "cl-basic_fetched-2026-12-11.obo", "CL:", "http://purl.obolibrary.org/obo/CL_{}"),
    "tissue_or_organ": ("UBERON", "uberon-basic_fetched-2026-12-11.obo", "UBERON:", "http://purl.obolibrary.org/obo/UBERON_{}"),
    "cell_line": ("Cellosaurus", "cellosaurus_fetched-2026-12-11.obo", "CVCL_", "https://www.cellosaurus.org/CVCL_{}"),
}
URLS = {   # OBO file -> where it comes from; CL and UBERON are fixed releases
    "cl-basic_fetched-2026-12-11.obo": "http://purl.obolibrary.org/obo/cl/releases/2026-11-13/cl-basic.obo",
    "uberon-basic_fetched-2026-12-11.obo": "http://purl.obolibrary.org/obo/uberon/releases/2026-11-05/uberon-basic.obo",
    # Cellosaurus publishes only its current release; ours is 57.0
    "cellosaurus_fetched-2026-12-11.obo": "https://ftp.expasy.org/databases/cellosaurus/cellosaurus.obo",
}
MAX_CANDIDATES = 10
FUZZY_CUTOFF = {"CL": 85, "UBERON": 85, "Cellosaurus": 90}
SYN = re.compile(r'^synonym:\s*"((?:[^"\\]|\\.)*)"\s+(EXACT|RELATED|NARROW|BROAD)')
SPLIT = re.compile(r"\s+and\s+|[,;/()+]")
CELL_SUFFIX = re.compile(r"(cells?|celllines?)$")


def out_dir(run_id):
    return run_dir(run_id) / "grounding"


# --- 1. dictionaries ------------------------------------------------------------------------------------------------
def parse_obo(path, prefix, cellosaurus=False):
    """{id: {"label", "names", "info"}} for non-obsolete terms whose id starts with prefix."""
    terms, cur = {}, None

    def flush():
        if cur and cur.get("id", "").startswith(prefix) and not cur.get("obsolete"):
            terms[cur["id"]] = cur
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if line.startswith("["):
                flush()
                cur = {"names": [], "info": {}} if line == "[Term]" else None
                continue
            if cur is None or ":" not in line:
                continue
            tag, val = line.split(":", 1)
            val = val.strip()
            if tag == "id":
                cur["id"] = val
            elif tag == "name":
                cur["label"] = val
                cur["names"].append((val, "label"))
            elif tag == "is_obsolete" and val == "true":
                cur["obsolete"] = True
            elif tag == "synonym":
                m = SYN.match(line)
                if m and (cellosaurus or m.group(2) in ("EXACT", "RELATED")):
                    # Cellosaurus marks every synonym RELATED; its synonyms are other spellings of the line's name
                    cur["names"].append((m.group(1), "EXACT" if cellosaurus else m.group(2)))
            elif tag == "def" and not cellosaurus:
                d = val.split('"')[1] if val.startswith('"') else val
                cur["info"]["definition"] = d if len(d) <= 160 else d[:157] + "..."
            elif cellosaurus and tag == "xref" and val.startswith("NCBI_TaxID:"):
                cur["info"].setdefault("species", []).append(val.split("!", 1)[-1].strip())
            elif cellosaurus and tag == "xref" and val.startswith("NCIt:"):
                cur["info"].setdefault("disease", []).append(val.split("!", 1)[-1].strip())
            elif cellosaurus and tag == "subset" and val not in ("Female", "Male", "Sex_unspecified", "Mixed_sex"):
                cur["info"].setdefault("kind", []).append(val.replace("_", " "))
            elif cellosaurus and tag == "comment" and "Problematic cell line" in val:
                cur["info"]["problematic"] = True
    flush()
    return terms


# --- 2. normalization -------------------------------------------------------------------------------------------------
def norm(t: str) -> str:
    t = (t or "").lower().replace("‐", "-").replace("‑", "-").replace("–", "-").replace("’", "'")
    t = re.sub(r"\s+", " ", t).strip().strip(".,;:\"'[]")
    return re.sub(r"^(the|a|an)\s+", "", t)


def compact(t: str) -> str:
    """Cellosaurus key: letters and digits only, without a trailing cell / cells / cell line(s)."""
    k = re.sub(r"[^a-z0-9]", "", norm(t))
    return CELL_SUFFIX.sub("", k) or k


def text_keys(t: str, ontology: str):
    if ontology == "Cellosaurus":
        return [compact(t)]
    return list(dict.fromkeys(singulars(norm(t))))


def index(terms, ontology):
    """normalized key -> {term id: scope}, scope = label / EXACT / RELATED (the strongest for that key)."""
    idx = defaultdict(dict)
    rank = {"label": 0, "EXACT": 1, "RELATED": 2}
    for tid, t in terms.items():
        for n, scope in t["names"]:
            k = compact(n) if ontology == "Cellosaurus" else norm(n)
            if k and rank[scope] < rank.get(idx[k].get(tid), 9):
                idx[k][tid] = scope
    return idx


def looks_like_code(name: str) -> bool:
    """A cell line name that can be matched inside a longer text: it has a digit or at least two capitals (HeLa,
    THP-1, 3T3-L1), so common words that are also line names (e.g. a line named after an organ) are not."""
    return bool(re.search(r"\d", name)) or sum(ch.isupper() for ch in name) >= 2


def word_index(terms, ontology):
    """For containment matching: [(key, words, term ids)] and word -> entries. CL / UBERON keys are split into words;
    Cellosaurus keys into compacted whitespace tokens, only for names that look like codes."""
    entries = []
    for tid, t in terms.items():
        for n, scope in t["names"]:
            if ontology == "Cellosaurus":
                if not looks_like_code(n):
                    continue
                forms = {code_words(n), code_words(n, hyphens=True)}
                minlen = 2 if re.search(r"\d", n) else 3
            else:
                forms, minlen = {tuple(norm(n).split())}, 3
            for words in forms:
                if words and sum(len(w) for w in words) >= minlen:
                    entries.append((n, words, tid))
    by_first, by_any = defaultdict(list), defaultdict(list)
    for e in entries:
        by_first[e[1][0]].append(e)
        if ontology != "Cellosaurus":
            for w in set(e[1]):
                by_any[w].append(e)
    return by_first, by_any


def code_words(name, hyphens=False):
    """Compacted tokens of a cell line name or text: split at spaces (THP-1 -> thp1), or also at hyphens
    (THP-1-derived -> thp, 1, derived)."""
    parts = re.split(r"[\s-]+" if hyphens else r"\s+", norm(name))
    return tuple(w for w in (re.sub(r"[^a-z0-9]", "", x) for x in parts) if w)


def text_words(text, ontology):
    """Words of a text with their variants (singular forms; compacted tokens for Cellosaurus)."""
    if ontology == "Cellosaurus":
        return set(code_words(text)) | set(code_words(text, hyphens=True))
    out = set()
    for w in norm(text).replace("/", " ").split():
        out |= set(singulars(w.strip("(),;")))
    return out


# --- 3. / 4. candidates and decision ----------------------------------------------------------------------------------
def candidates_for(text, ontology, idx, keys_list, by_first, by_any):
    cands = {}

    def add(tid, via, score, key):
        if tid not in cands or cands[tid]["score"] < score:
            cands[tid] = {"term": tid, "via": via, "score": score, "key": key}
    exact = {}
    for k in text_keys(text, ontology):
        for tid, scope in idx.get(k, {}).items():
            exact.setdefault(tid, scope)
    strong = [tid for tid, scope in exact.items() if scope in ("label", "EXACT")]
    if len(exact) == 1 and strong:
        return [{"term": strong[0], "via": "exact", "score": 100, "key": text}], "exact"
    for tid in exact:
        add(tid, "exact", 100, text)
    words = text_words(text, ontology)
    for w in words:
        for name, kw, tid in by_first.get(w, ()):
            if set(kw) <= words:
                add(tid, "contained", 90 + min(len(kw), 9), name)
    # the other direction (CL / UBERON): terms that contain every word of the text, fewest extra words first
    # ("skeletal muscle" -> skeletal muscle tissue, "photoreceptor" -> photoreceptor cell)
    own = norm(text).split()
    if ontology != "Cellosaurus" and own:
        variants = [set(singulars(w.strip("(),;"))) for w in own]
        pool = {e for v in variants[0] for e in by_any.get(v, ())} if len(own) == 1 else \
               {e for v in variants[0] for e in by_any.get(v, ())} & {e for v in variants[-1] for e in by_any.get(v, ())}
        for name, kw, tid in pool:
            extra = len(kw) - len(own)
            if 0 < extra <= 3 and all(v & set(kw) for v in variants):
                add(tid, "contains", 89 - extra, name)
    parts = [p for p in SPLIT.split(text) if p and p.strip() and norm(p) != norm(text)]
    for p in parts:
        for k in text_keys(p, ontology):
            for tid in idx.get(k, ()):
                add(tid, "part", 99.5, p.strip())
    scorer = fuzz.ratio if ontology == "Cellosaurus" else fuzz.token_sort_ratio
    for q in [text] + parts:
        qk = text_keys(q, ontology)[-1] if ontology != "Cellosaurus" else compact(q)
        if len(qk) < 3:
            continue
        for key, score, _ in process.extract(qk, keys_list, scorer=scorer, limit=25,
                                             score_cutoff=FUZZY_CUTOFF[ontology]):
            for tid in idx[key]:
                add(tid, "fuzzy", round(score, 1), key)
    ranked = sorted(cands.values(), key=lambda c: ({"exact": 0, "part": 1, "contained": 2, "contains": 3, "fuzzy": 4}[c["via"]], -c["score"], c["term"]))
    ranked = ranked[:MAX_CANDIDATES]
    return ranked, ("model" if ranked else "no_match")


def build_candidates(run_id):
    cr = CFG["extract"].get("context_class_run")
    cat = {r["id"]: r["category"] for r in read_jsonl(run_dir(run_id) / cr / "categories.jsonl")}
    texts = [r for r in read_jsonl(run_dir(run_id) / "texts.jsonl") if cat.get(r["id"]) in SOURCES]
    out = out_dir(run_id)
    out.mkdir(parents=True, exist_ok=True)
    stats = {}
    with open(out / "candidates.jsonl", "w") as f:
        for category, (ontology, fname, prefix, _) in SOURCES.items():
            t0 = time.time()
            terms = parse_obo(download(URLS[fname], OBO / fname), prefix, cellosaurus=ontology == "Cellosaurus")
            idx = index(terms, ontology)
            keys_list = list(idx)
            by_first, by_any = word_index(terms, ontology)
            mine = [r for r in texts if cat[r["id"]] == category]
            decision = Counter()
            for r in mine:
                cands, how = candidates_for(r["text"], ontology, idx, keys_list, by_first, by_any)
                for c in cands:
                    t = terms[c["term"]]
                    c["label"] = t.get("label", "")
                    c["info"] = t["info"]
                decision[how] += 1
                f.write(json.dumps({"id": r["id"], "text": r["text"], "kind": r["kind"], "category": category,
                                    "ontology": ontology, "n_valid_claims": r["n_valid_claims"],
                                    "example": r["example"], "decision": how, "candidates": cands},
                                   ensure_ascii=False) + "\n")
            stats[ontology] = {"terms": len(terms), "keys": len(keys_list), "texts": len(mine),
                               "decision": dict(decision), "seconds": round(time.time() - t0)}
            print(f"[grounding] {ontology}: {len(terms)} terms, {len(keys_list)} keys; {len(mine)} texts -> "
                  f"{dict(decision)} ({stats[ontology]['seconds']} s)", flush=True)
    (out / "candidates_stats.json").write_text(json.dumps(stats, indent=2))
    print(f"[grounding] -> {out / 'candidates.jsonl'}")


# --- 5. model choice ---------------------------------------------------------------------------------------------------
PROMPT_VERSION = "v2"   # v2: every candidate the text names (a list), not one
MAX_TOKENS = 80
KIND = {"CL": "cell type", "UBERON": "tissue or organ", "Cellosaurus": "cell line"}


def system_prompt():
    return "\n".join([
        "You link a short text to an ontology term. Another model extracted the text from a biomedical abstract as the "
        "cell type, tissue or cell line in which a protein's subcellular location was observed. You get the text, the "
        "sentence it comes from, and numbered candidate terms from an ontology (Cell Ontology, UBERON or Cellosaurus).",
        "",
        "Rules:",
        "- Choose every candidate the text names: a text that lists several cell lines, cell types or tissues "
        "(HeLa and COS-7; T and B cells) gets one candidate for each of them that is offered.",
        "- For each thing the text names, choose the candidate that names it, at most one per thing.",
        "- If the text is more specific than every candidate, choose the closest broader candidate that is still "
        "correct (e.g. 'primary hippocampal neurons' -> neuron when no hippocampal neuron is offered).",
        "- Words like human, primary, cultured, isolated, mouse do not change the term.",
        "- Cell lines: the candidate must be the same line the text names, not a derivative or subclone unless the "
        "text names it; a differentiated state of a line (THP-1 macrophages, 3T3-L1 adipocytes) is still that line. "
        "If several lines share the name, use the sentence and the species to pick one.",
        "- Leave out candidates that are not correct (another cell type, another line, a broader term that would be "
        "wrong); answer an empty list when no candidate is correct or the text does not name a cell type, tissue or "
        "cell line.",
        "",
        'Answer with JSON: {"choices": ["C1", ...]} (an empty list for none).'])


def describe(c):
    info = c.get("info", {})
    bits = []
    if info.get("definition"):
        bits.append(info["definition"])
    if info.get("species"):
        bits.append("species: " + ", ".join(info["species"]))
    if info.get("kind"):
        bits.append("kind: " + ", ".join(info["kind"]))
    if info.get("disease"):
        bits.append("disease: " + ", ".join(info["disease"][:2]))
    if info.get("problematic"):
        bits.append("marked problematic (misidentified or contaminated) by Cellosaurus")
    return f"{c['label']}" + (f" ({'; '.join(bits)})" if bits else "")


def user_message(r):
    e = r["example"]
    lines = [f"Text: {r['text']}", f"Looking for: a {KIND[r['ontology']]} ({r['ontology']})",
             f"Sentence: {e['sentence']}", "Candidates:"]
    lines += [f"C{k}: {describe(c)}" for k, c in enumerate(r["candidates"], 1)]
    return "\n".join(lines)


def schema(r):
    n = len(r["candidates"])
    return {"type": "object", "properties": {"choices": {"type": "array", "maxItems": n,
            "items": {"type": "string", "enum": [f"C{k}" for k in range(1, n + 1)]}}},
            "required": ["choices"], "additionalProperties": False}


async def choose_one(client, r, sys_msg, out, lock, progress, log):
    from locx.extract.context_categories import L
    body = dict(model=L["served_name"], temperature=0.0, max_tokens=MAX_TOKENS,
                messages=[{"role": "system", "content": sys_msg}, {"role": "user", "content": user_message(r)}],
                response_format={"type": "json_schema", "json_schema": {"name": "grounding", "schema": schema(r)}})
    row = {"id": r["id"], "ontology": r["ontology"]}
    for attempt in range(4):
        try:
            resp = await client.chat.completions.create(**body)
            content = resp.choices[0].message.content
            row.update(attempts=attempt + 1, content=content)
            try:
                row["choices"] = list(dict.fromkeys(json.loads(content)["choices"]))
                row["status"] = "ok"
            except (json.JSONDecodeError, KeyError, TypeError) as e:
                row.update(status="bad_json", error=f"{type(e).__name__}: {e}"[:200])
            break
        except Exception as e:  # network / HTTP errors: retried
            row.update(status="error", attempts=attempt + 1, error=f"{type(e).__name__}: {e}"[:200])
            if attempt < 3:
                await asyncio.sleep(5 * (attempt + 1))
    async with lock:
        out.write(json.dumps(row, ensure_ascii=False) + "\n")
        out.flush()
        progress[0] += 1
        n, total, t0 = progress
        if n % 500 == 0 or n == total:
            el = time.time() - t0
            rate = n / el if el else 0
            msg = f"[grounding] {n}/{total} ({rate:.1f}/s, elapsed {el / 60:.1f} min, ETA {(total - n) / rate / 60 if rate else 0:.1f} min)"
            print(msg, flush=True)
            log.write(msg + "\n")
            log.flush()


def choose(run_id, run_name, dev, concurrency):
    from openai import AsyncOpenAI
    from locx.config import secret
    from locx.extract.context_categories import L, live_endpoints
    rows = [r for r in read_jsonl(out_dir(run_id) / "candidates.jsonl") if r["decision"] == "model"]
    if dev:
        rng = random.Random(CFG["corpus"]["seed"])
        by_o = defaultdict(list)
        for r in rows:
            by_o[r["ontology"]].append(r)
        share = {"CL": dev * 4 // 10, "UBERON": dev * 2 // 10}
        share["Cellosaurus"] = dev - sum(share.values())
        rows = [x for o, n in share.items() for x in rng.sample(by_o[o], min(n, len(by_o[o])))]
    eps = live_endpoints()
    if not eps:
        sys.exit("[grounding] no vLLM server answers")
    run_name = run_name or f"ctxground-{'dev' + str(dev) if dev else 'all'}_{L['served_name']}_{datetime.now():%Y%m%d-%H%M}"
    d = out_dir(run_id) / run_name
    d.mkdir(parents=True, exist_ok=True)
    done = {r["id"] for r in read_jsonl(d / "raw.jsonl") if r["status"] != "error"} if (d / "raw.jsonl").exists() else set()
    todo = [r for r in rows if r["id"] not in done]
    sys_msg = system_prompt()
    meta = {"run": run_name, "extraction_run": run_id, "context_class_run": CFG["extract"]["context_class_run"],
            "model": L["model"], "served_name": L["served_name"], "prompt_version": PROMPT_VERSION,
            "prompt_sha256": hashlib.sha256(sys_msg.encode()).hexdigest(), "temperature": 0.0, "max_tokens": MAX_TOKENS,
            "endpoints": eps, "concurrency_per_endpoint": concurrency, "dev": dev, "n_texts": len(rows),
            "input_sha256": hashlib.sha256((out_dir(run_id) / "candidates.jsonl").read_bytes()).hexdigest(),
            "started": datetime.now().isoformat(timespec="seconds")}
    if dev:
        with open(d / "selected.jsonl", "w") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"[grounding] run {run_name}: {len(rows)} texts, {len(done)} done, {len(todo)} to do, endpoints {eps}", flush=True)

    async def run_all():
        queue = asyncio.Queue()
        for r in todo:
            queue.put_nowait(r)
        lock, progress = asyncio.Lock(), [0, len(todo), time.time()]
        clients = [AsyncOpenAI(base_url=ep, api_key=secret("VLLM_API_KEY"), timeout=300, max_retries=0) for ep in eps]
        with open(d / "raw.jsonl", "a") as out, open(d / "progress.log", "a") as log:
            async def worker(c):
                while True:
                    try:
                        r = queue.get_nowait()
                    except asyncio.QueueEmpty:
                        return
                    await choose_one(c, r, sys_msg, out, lock, progress, log)
            await asyncio.gather(*(worker(c) for c in clients for _ in range(concurrency)))
    t0 = time.time()
    asyncio.run(run_all())
    last = {r["id"]: r for r in read_jsonl(d / "raw.jsonl")}
    status = Counter(r["status"] for r in last.values())
    choice = Counter(min(len(r["choices"]), 3) for r in last.values() if r["status"] == "ok")
    meta.update(finished=datetime.now().isoformat(timespec="seconds"), wall_s=round(time.time() - t0, 1),
                status=dict(status), choices=dict(choice))
    (d / "run.json").write_text(json.dumps(meta, indent=2))
    print(f"[grounding] {dict(status)} terms chosen per text (3 = 3 or more): {dict(sorted(choice.items()))} -> {d}")
    if dev:
        review(run_id, run_name)
    return run_name


def review(run_id, run_name):
    from locx.config import REPORTS
    d = out_dir(run_id) / run_name
    sel = {r["id"]: r for r in read_jsonl(d / "selected.jsonl")}
    ans = {r["id"]: r for r in read_jsonl(d / "raw.jsonl")}
    lines = [f"# Context grounding, {run_name}", "",
             "Texts the model had to choose for (40% CL, 20% UBERON, 40% Cellosaurus, random). Chosen term in bold.", "",
             "| # | ontology | text | chosen | other candidates | sentence |", "|---|---|---|---|---|---|"]
    for k, (i, r) in enumerate(sel.items(), 1):
        idxs = [int(c[1:]) - 1 for c in ans.get(i, {}).get("choices", [])]
        chosen = "; ".join(f"**{r['candidates'][k]['label']}** ({r['candidates'][k]['term']})" for k in idxs) or "**none**"
        others = "; ".join(c["label"] for j, c in enumerate(r["candidates"]) if j not in idxs)[:160]
        sent = r["example"]["sentence"].replace("|", "/")
        lines.append(f"| {k} | {r['ontology']} | {r['text'].replace('|', '/')} | {chosen} | {others.replace('|', '/')} | "
                     f"{sent if len(sent) <= 150 else sent[:147] + '...'} |")
    out = REPORTS / f"context_grounding_{run_name}.md"
    out.write_text("\n".join(lines) + "\n")
    print(f"[grounding] review sheet -> {out}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["candidates", "choose", "review"])
    ap.add_argument("--run-id", default=CFG["extract"]["main_run"])
    ap.add_argument("--run")
    ap.add_argument("--dev", type=int, default=0)
    ap.add_argument("--concurrency", type=int, default=64)
    a = ap.parse_args()
    if a.step == "candidates":
        build_candidates(a.run_id)
    elif a.step == "choose":
        choose(a.run_id, a.run, a.dev, a.concurrency)
    else:
        review(a.run_id, a.run)


if __name__ == "__main__":
    main()
