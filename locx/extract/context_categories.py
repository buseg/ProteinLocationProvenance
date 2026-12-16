"""Context classification: one context category per distinct free-text context of an extraction run.

The extraction model wrote each claim's conditions and cell type as free text. This pass shows a language model each
distinct text once (with the sentence of one claim that uses it) and lets it pick one category from the values of
locx:ContextCategory, read from the locx ontology (token, label and definition). The answer is constrained to those
tokens by a JSON schema, so the model writes no free text and no identifiers.

  python -m locx.extract.context_categories texts                 # distinct texts -> data/contexts/<run>/texts.jsonl
  python -m locx.extract.context_categories classify --dev 200    # dev run: 100 most frequent + 100 random texts
  python -m locx.extract.context_categories classify              # all texts (resumable with --class-run ID)
  python -m locx.extract.context_categories review --class-run ID # markdown sheet for manual review

Outputs per classification run (data/contexts/<run>/<class run>/): raw.jsonl (one answer per text), run.json
(settings, timing, counts), categories.jsonl (text id -> category token).
"""
import argparse
import asyncio
import hashlib
import json
import random
import sys
import time
from collections import Counter
from datetime import datetime

from openai import AsyncOpenAI

from locx import ontology as O
from locx.config import CFG, DATA, REPORTS, secret
from locx.io import read_jsonl

L = CFG["llm"]
PROMPT_VERSION = "v3"
SCHEMA_VERSION = "1"
MAX_TOKENS = 40
RETRIES = 3
KINDS = {"condition": "a condition under which the claim holds", "cell_type": "the cell type or cell line the claim is about"}


def run_dir(run_id):
    return DATA / "contexts" / run_id


def norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def text_id(kind: str, text: str) -> str:
    return hashlib.sha1(f"{kind}\t{norm(text)}".encode()).hexdigest()[:12]


# --- distinct texts ----------------------------------------------------------------------------------------------
def collect(run_id):
    """Every distinct (kind, normalized text) over all claims of the run, with its claim count and one example claim
    (the first by PMID and claim id). Reads claims.jsonl (make validate), not claims_final.jsonl: the RDF build that
    writes the latter needs the categories first. Valid here = valid after the Python checks, before SHACL."""
    texts = {}
    claims = sorted(read_jsonl(DATA / "runs" / run_id / "claims.jsonl"), key=lambda c: (int(c["pmid"]), c["claim_id"]))
    for c in claims:
        pairs = [("condition", t) for t in c.get("conditions") or []] + \
                ([("cell_type", c["cell_type"])] if c.get("cell_type") else [])
        for kind, t in pairs:
            if not t or not t.strip():
                continue
            tid = text_id(kind, t)
            if tid not in texts:
                texts[tid] = {"id": tid, "kind": kind, "text": " ".join(t.split()), "n_claims": 0, "n_valid_claims": 0,
                              "example": {"pmid": c["pmid"], "claim_id": c["claim_id"], "sentence": c["sentence_text"],
                                          "protein": c["protein"]["symbol"], "location": c["location"]["label"],
                                          "polarity": c["polarity"]}}
            texts[tid]["n_claims"] += 1
            texts[tid]["n_valid_claims"] += bool(c["valid_provisional"])
    out = run_dir(run_id)
    out.mkdir(parents=True, exist_ok=True)
    rows = sorted(texts.values(), key=lambda r: (-r["n_claims"], r["kind"], r["text"]))
    with open(out / "texts.jsonl", "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    by_kind = Counter(r["kind"] for r in rows)
    print(f"[contexts] {len(claims)} claims -> {len(rows)} distinct texts {dict(by_kind)} -> {out / 'texts.jsonl'}")


# --- prompt and schema (read from the ontology) ------------------------------------------------------------------
def categories():
    """[(token, label, definition)] in the ontology's order."""
    g = O.graph()
    from rdflib.namespace import RDFS
    out = []
    for token, iri in O.values("ContextCategory").items():
        node = O.expand(iri)
        out.append((token, str(g.value(node, RDFS.label)), str(g.value(node, RDFS.comment))))
    return out


def system_prompt():
    lines = ["You classify short texts that describe the context of a protein subcellular localization claim from a "
             "biomedical abstract. Another model extracted the claim and wrote its conditions and its cell type as "
             "free text. For one such text, choose the single category that best describes what the text is.",
             "", "Categories:"]
    for token, label, definition in categories():
        lines.append(f"- {token} ({label}): {definition}")
    lines += ["", "Rules:",
              "- Judge what the text itself describes; the sentence is only there to resolve ambiguous words.",
              "- A text written as a condition can still be a cell line, cell type or tissue, and the other way round.",
              "- If the text names several things, choose the category of the main one (e.g. 'EGF-stimulated HeLa "
              "cells' as a condition is stimulus_or_stress).",
              "- basal is only for the normal, unmanipulated state; quiescence is cell_cycle_phase.",
              "- An engineered mutant is perturbation; a mutation found in patients is disease_or_infection.",
              "- Cancer: cells or tumour tissue named by the cancer (breast cancer cells, glioma cells, tumour cells) "
              "are cancer_cells; a named cancer cell line (HeLa, MCF-7) is cell_line; cancer stated as a condition "
              "compared with a normal state (in tumour versus normal tissue, in cancer patients) is disease_or_infection.",
              "- mechanism is for how the localization comes about (mediated by, dependent on, via, promoted by a "
              "partner or pathway); a named manipulation or exposure that changes it (knockdown, a drug) is "
              "perturbation or stimulus_or_stress.",
              "- Use not_a_context for placeholders (not_stated), methods, locations or protein names.",
              "", 'Answer with JSON: {"category": "<token>"}.']
    return "\n".join(lines)


def user_message(r):
    e = r["example"]
    return (f"Text: {r['text']}\nWritten as: {r['kind']} ({KINDS[r['kind']]})\n"
            f"Claim: {e['protein']} is {'not ' if e['polarity'] == 'absent' else ''}located in {e['location']}\n"
            f"Sentence: {e['sentence']}")


def schema():
    return {"type": "object", "properties": {"category": {"type": "string", "enum": [t for t, _, _ in categories()]}},
            "required": ["category"], "additionalProperties": False}


# --- classification run -------------------------------------------------------------------------------------------
def live_endpoints():
    """The configured vLLM servers that answer right now."""
    import requests
    eps = L.get("endpoints") or [L["endpoint"]]
    ok = []
    for ep in eps:
        try:
            if requests.get(ep + "/models", headers={"Authorization": f"Bearer {secret('VLLM_API_KEY')}"}, timeout=5).ok:
                ok.append(ep)
        except requests.RequestException:
            pass
    return ok


async def classify_one(client, r, sys_msg, sch, out, lock, progress, log):
    body = dict(model=L["served_name"], temperature=0.0, max_tokens=MAX_TOKENS,
                messages=[{"role": "system", "content": sys_msg}, {"role": "user", "content": user_message(r)}],
                response_format={"type": "json_schema", "json_schema": {"name": "context_category", "schema": sch}})
    row = {"id": r["id"], "kind": r["kind"], "text": r["text"]}
    for attempt in range(RETRIES + 1):
        try:
            resp = await client.chat.completions.create(**body)
            content = resp.choices[0].message.content
            row.update(attempts=attempt + 1, content=content, prompt_tokens=resp.usage.prompt_tokens)
            try:
                row["category"] = json.loads(content)["category"]
                row["status"] = "ok"
            except (json.JSONDecodeError, KeyError, TypeError) as e:
                row.update(status="bad_json", error=f"{type(e).__name__}: {e}"[:200])
            break
        except Exception as e:  # network / HTTP errors: retried
            row.update(status="error", attempts=attempt + 1, error=f"{type(e).__name__}: {e}"[:200])
            if attempt < RETRIES:
                await asyncio.sleep(5 * (attempt + 1))
    async with lock:
        out.write(json.dumps(row, ensure_ascii=False) + "\n")
        out.flush()
        progress[0] += 1
        n, total, t0 = progress
        if n % 500 == 0 or n == total:
            el = time.time() - t0
            rate = n / el if el else 0
            eta = (total - n) / rate if rate else 0
            msg = f"[contexts] {n}/{total} ({rate:.1f}/s, elapsed {el / 60:.1f} min, ETA {eta / 60:.1f} min)"
            print(msg, flush=True)
            log.write(msg + "\n")
            log.flush()


async def run_all(todo, path, eps, concurrency, log):
    sys_msg, sch = system_prompt(), schema()
    queue = asyncio.Queue()
    for r in todo:
        queue.put_nowait(r)
    lock, progress = asyncio.Lock(), [0, len(todo), time.time()]
    clients = [AsyncOpenAI(base_url=ep, api_key=secret("VLLM_API_KEY"), timeout=300, max_retries=0) for ep in eps]
    with open(path, "a") as out:
        async def worker(client):
            while True:
                try:
                    r = queue.get_nowait()
                except asyncio.QueueEmpty:
                    return
                await classify_one(client, r, sys_msg, sch, out, lock, progress, log)
        await asyncio.gather(*(worker(c) for c in clients for _ in range(concurrency)))


def classify(run_id, class_run, dev, concurrency):
    texts = list(read_jsonl(run_dir(run_id) / "texts.jsonl"))
    if dev:
        rng = random.Random(CFG["corpus"]["seed"])
        top = texts[:dev // 2]
        rest = texts[dev // 2:]
        texts = top + rng.sample(rest, dev - len(top))
    eps = live_endpoints()
    if not eps:
        sys.exit("[contexts] no vLLM server answers (make serve / make serve2)")
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    class_run = class_run or f"ctxcat-{'dev' + str(dev) if dev else 'all'}_{L['served_name']}_{stamp}"
    d = run_dir(run_id) / class_run
    d.mkdir(parents=True, exist_ok=True)
    done = {r["id"] for r in read_jsonl(d / "raw.jsonl") if r["status"] != "error"} if (d / "raw.jsonl").exists() else set()
    todo = [r for r in texts if r["id"] not in done]
    sys_msg = system_prompt()
    meta = {"class_run": class_run, "extraction_run": run_id, "model": L["model"], "served_name": L["served_name"],
            "prompt_version": PROMPT_VERSION, "prompt_sha256": hashlib.sha256(sys_msg.encode()).hexdigest(),
            "schema_version": SCHEMA_VERSION, "temperature": 0.0, "max_tokens": MAX_TOKENS, "endpoints": eps,
            "concurrency_per_endpoint": concurrency, "dev": dev, "n_texts": len(texts),
            "input_sha256": hashlib.sha256((run_dir(run_id) / "texts.jsonl").read_bytes()).hexdigest(),
            "started": datetime.now().isoformat(timespec="seconds")}
    if dev:
        with open(d / "texts_selected.jsonl", "w") as f:
            for r in texts:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"[contexts] run {class_run}: {len(texts)} texts, {len(done)} done, {len(todo)} to do, endpoints {eps}, "
          f"concurrency {concurrency} each", flush=True)
    t0 = time.time()
    with open(d / "progress.log", "a") as log:
        asyncio.run(run_all(todo, d / "raw.jsonl", eps, concurrency, log))
    last = {}
    for r in read_jsonl(d / "raw.jsonl"):
        last[r["id"]] = r
    status = Counter(r["status"] for r in last.values())
    cats = Counter(r.get("category") for r in last.values() if r["status"] == "ok")
    with open(d / "categories.jsonl", "w") as f:
        for r in last.values():
            if r["status"] == "ok":
                f.write(json.dumps({"id": r["id"], "kind": r["kind"], "category": r["category"]}) + "\n")
    meta.update(finished=datetime.now().isoformat(timespec="seconds"), wall_s=round(time.time() - t0, 1),
                status=dict(status), categories=dict(cats.most_common()))
    (d / "run.json").write_text(json.dumps(meta, indent=2))
    print(f"[contexts] {dict(status)} | {dict(cats.most_common())} -> {d}")
    return class_run


def review(run_id, class_run):
    d = run_dir(run_id) / class_run
    sel = {r["id"]: r for r in read_jsonl(d / ("texts_selected.jsonl" if (d / "texts_selected.jsonl").exists() else "../texts.jsonl"))}
    cat = {r["id"]: r["category"] for r in read_jsonl(d / "categories.jsonl")}
    labels = {t: lab for t, lab, _ in categories()}
    rows = [sel[i] for i in sel if i in cat]
    lines = [f"# Context categories, {class_run}", "",
             f"{len(rows)} texts (first half: most frequent; second half: random). Columns: category chosen by the "
             "model, how the text was written (condition / cell type), claims using it, the text, one sentence.", "",
             "| # | category | written as | claims | text | example sentence |", "|---|---|---|---|---|---|"]
    for k, r in enumerate(rows, 1):
        s = r["example"]["sentence"].replace("|", "\\|")
        s = s if len(s) <= 180 else s[:177] + "..."
        lines.append(f"| {k} | {labels.get(cat[r['id']], cat[r['id']])} | {r['kind']} | {r['n_claims']} | "
                     f"{r['text'].replace('|', '/')} | {s} |")
    out = REPORTS / f"context_categories_{class_run}.md"
    out.write_text("\n".join(lines) + "\n")
    print(f"[contexts] review sheet -> {out}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["texts", "classify", "review"])
    ap.add_argument("--run-id", default=CFG["extract"]["main_run"])
    ap.add_argument("--class-run")
    ap.add_argument("--dev", type=int, default=0)
    ap.add_argument("--concurrency", type=int, default=64)
    a = ap.parse_args()
    if a.step == "texts":
        collect(a.run_id)
    elif a.step == "classify":
        cr = classify(a.run_id, a.class_run, a.dev, a.concurrency)
        if a.dev:
            review(a.run_id, cr)
    else:
        review(a.run_id, a.class_run)


if __name__ == "__main__":
    main()
