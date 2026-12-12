"""Evaluation of the context grounding (rubric: reports/grounding_eval_rubric.md).

  python -m locx.analysis.grounding_eval sample   # -> reports/grounding_eval/ (blind batches + key)
  python -m locx.analysis.grounding_eval score    # judges' answers -> reports/grounding_eval.json

Judges write reports/grounding_eval/judge_<k>.jsonl: {"id", "choices": ["C1", ...], "ambiguous": bool}; the second
judge writes second_judge.jsonl.
"""
import argparse
import json
import random
from collections import defaultdict

from locx.config import CFG, REPORTS
from locx.extract.context_grounding import describe, out_dir
from locx.io import read_jsonl

OUT = REPORTS / "grounding_eval"
STRATA = {"CL": 40, "UBERON": 20, "Cellosaurus": 40}
NONE_PER_ONTOLOGY = 5
N_BATCHES, N_SECOND = 4, 30


def system_choices(run_id, grounding_run):
    cands = {r["id"]: r for r in read_jsonl(out_dir(run_id) / "candidates.jsonl")}
    last = {r["id"]: r for r in read_jsonl(out_dir(run_id) / grounding_run / "raw.jsonl")}
    out = {}
    for i, r in cands.items():
        if r["decision"] == "exact":
            out[i] = ("exact", ["C1"])
        elif r["decision"] == "model":
            out[i] = ("model", last[i]["choices"])
    return cands, out


def sample():
    run_id, gr = CFG["extract"]["main_run"], CFG["extract"]["context_grounding_run"]
    cands, sysc = system_choices(run_id, gr)
    rng = random.Random(CFG["corpus"]["seed"])
    picked = []
    for o, n in STRATA.items():
        pool = [i for i, (m, ch) in sysc.items() if cands[i]["ontology"] == o and ch and cands[i]["n_valid_claims"] > 0]
        ex = [i for i in pool if sysc[i][0] == "exact"]
        mo = [i for i in pool if sysc[i][0] == "model"]
        n_ex = round(n * len(ex) / len(pool))
        picked += rng.sample(ex, n_ex) + rng.sample(mo, n - n_ex)
        nones = [i for i, (m, ch) in sysc.items() if cands[i]["ontology"] == o and m == "model" and not ch
                 and cands[i]["n_valid_claims"] > 0]
        picked += rng.sample(nones, min(NONE_PER_ONTOLOGY, len(nones)))
    rng.shuffle(picked)
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "key.jsonl", "w") as f:   # the system's answers: for scoring only, never shown to judges
        for i in picked:
            f.write(json.dumps({"id": i, "ontology": cands[i]["ontology"], "method": sysc[i][0],
                                "choices": sysc[i][1], "n_valid_claims": cands[i]["n_valid_claims"]}) + "\n")
    blind = []
    for i in picked:
        r = cands[i]
        lst = r["candidates"][:1] if sysc[i][0] == "exact" else r["candidates"]
        blind.append({"id": i, "text": r["text"], "written_as": r["kind"], "looking_for": r["ontology"],
                      "sentence": r["example"]["sentence"],
                      "candidates": {f"C{k}": describe(c) for k, c in enumerate(lst, 1)}})
    for b in range(N_BATCHES):
        with open(OUT / f"batch_{b + 1}.jsonl", "w") as f:
            for r in blind[b::N_BATCHES]:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(OUT / "batch_second.jsonl", "w") as f:
        for r in rng.sample(blind, N_SECOND):
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"[grounding-eval] {len(picked)} texts -> {OUT}")


def score():
    key = {r["id"]: r for r in read_jsonl(OUT / "key.jsonl")}
    judged = {}
    for b in range(N_BATCHES):
        for r in read_jsonl(OUT / f"judge_{b + 1}.jsonl"):
            judged[r["id"]] = r
    if set(key) - set(judged):
        raise SystemExit(f"[grounding-eval] {len(set(key) - set(judged))} texts not judged")

    def stats(ids):
        tp = sum(len(set(key[i]["choices"]) & set(judged[i]["choices"])) for i in ids)
        sys_n = sum(len(key[i]["choices"]) for i in ids)
        judge_n = sum(len(judged[i]["choices"]) for i in ids)
        return {"texts": len(ids), "exact_agreement": round(sum(set(key[i]["choices"]) == set(judged[i]["choices"])
                                                                 for i in ids) / len(ids), 3) if ids else None,
                "term_precision": round(tp / sys_n, 3) if sys_n else None,
                "term_recall": round(tp / judge_n, 3) if judge_n else None}
    with_terms = [i for i in key if key[i]["choices"]]
    nones = [i for i in key if not key[i]["choices"]]
    out = {"texts": len(key), "with_terms": stats(with_terms),
           "none_precision": round(sum(not judged[i]["choices"] for i in nones) / len(nones), 3) if nones else None,
           "none_texts": len(nones),
           "by_ontology": {o: stats([i for i in with_terms if key[i]["ontology"] == o]) for o in STRATA},
           "by_method": {m: stats([i for i in with_terms if key[i]["method"] == m]) for m in ("exact", "model")},
           "ambiguous": sum(bool(judged[i].get("ambiguous")) for i in key)}
    sec = OUT / "second_judge.jsonl"
    if sec.exists():
        sj = {r["id"]: set(r["choices"]) for r in read_jsonl(sec)}
        both = [i for i in sj if i in judged]
        out["second_judge"] = {"n": len(both), "same_set": round(sum(sj[i] == set(judged[i]["choices"]) for i in both) / len(both), 3)}
    (REPORTS / "grounding_eval.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["sample", "score"])
    a = ap.parse_args()
    sample() if a.step == "sample" else score()


if __name__ == "__main__":
    main()
