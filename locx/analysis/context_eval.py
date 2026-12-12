"""Evaluation of the context categories (rubric: reports/context_eval_rubric.md).

  python -m locx.analysis.context_eval sample [--per-category 10]   # -> reports/context_eval/sample.jsonl + judge batches
  python -m locx.analysis.context_eval score                        # judges' answers -> reports/context_eval.json

Judges (blind: they do not see the model's category) write one JSON line per text to
reports/context_eval/judge_<batch>.jsonl: {"id": ..., "category": <token>, "ambiguous": true|false}; the second judge
writes reports/context_eval/second_judge.jsonl for a random 30.
"""
import argparse
import json
import random
from collections import Counter, defaultdict

from locx import ontology as O
from locx.config import CFG, REPORTS
from locx.extract.context_categories import categories, run_dir
from locx.io import read_jsonl

OUT = REPORTS / "context_eval"
N_BATCHES = 5
N_SECOND = 30


def active():
    run_id = CFG["extract"]["main_run"]
    cr = CFG["extract"].get("context_class_run")
    if not cr:
        raise SystemExit("[context-eval] set extract.context_class_run in config.yaml")
    return run_id, cr


def sample(per_category):
    run_id, cr = active()
    texts = {r["id"]: r for r in read_jsonl(run_dir(run_id) / "texts.jsonl")}
    cat = {r["id"]: r["category"] for r in read_jsonl(run_dir(run_id) / cr / "categories.jsonl")}
    by_cat = defaultdict(list)
    for i, c in sorted(cat.items()):
        if texts[i]["n_valid_claims"] > 0:
            by_cat[c].append(i)
    rng = random.Random(CFG["corpus"]["seed"])
    picked = []
    for c, _, _ in categories():
        ids = by_cat.get(c, [])
        picked += [(i, c) for i in rng.sample(ids, min(per_category, len(ids)))]
    rng.shuffle(picked)
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "sample.jsonl", "w") as f:   # with the model's category: for scoring only, never shown to judges
        for i, c in picked:
            f.write(json.dumps({**texts[i], "model_category": c}, ensure_ascii=False) + "\n")
    blind = [{k: texts[i][k] for k in ("id", "text", "kind", "example")} for i, _ in picked]
    for b in range(N_BATCHES):
        with open(OUT / f"batch_{b + 1}.jsonl", "w") as f:
            for r in blind[b::N_BATCHES]:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    second = rng.sample(blind, min(N_SECOND, len(blind)))
    with open(OUT / "batch_second.jsonl", "w") as f:
        for r in second:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    defs = "\n".join(f"- {t} ({lab}): {d}" for t, lab, d in categories())
    (OUT / "categories.md").write_text("# Context categories (from the locx ontology)\n\n" + defs + "\n")
    print(f"[context-eval] {len(picked)} texts ({dict(Counter(c for _, c in picked))}) -> {OUT}")


def score():
    run_id, cr = active()
    s = {r["id"]: r for r in read_jsonl(OUT / "sample.jsonl")}
    judged = {}
    for b in range(N_BATCHES):
        for r in read_jsonl(OUT / f"judge_{b + 1}.jsonl"):
            judged[r["id"]] = r
    missing = set(s) - set(judged)
    if missing:
        raise SystemExit(f"[context-eval] {len(missing)} texts not judged yet")
    counting = {t for t, i in O.values("ContextCategory").items() if i in set(O.members("ConditionCategory"))}
    rows = [(s[i], judged[i]) for i in s]

    def rate(pairs, weight=False):
        w = [(r["n_valid_claims"] if weight else 1) for r, _ in pairs]
        ok = [r["model_category"] == j["category"] for r, j in pairs]
        okc = [(r["model_category"] in counting) == (j["category"] in counting) for r, j in pairs]
        tot = sum(w)
        return {"n": len(pairs), "exact": round(sum(x * y for x, y in zip(ok, w)) / tot, 3),
                "counting": round(sum(x * y for x, y in zip(okc, w)) / tot, 3)}
    per_cat = {}
    for c, _, _ in categories():
        pc = [(r, j) for r, j in rows if r["model_category"] == c]
        if pc:
            per_cat[c] = {"n": len(pc), "correct": sum(r["model_category"] == j["category"] for r, j in pc)}
    confusion = Counter((r["model_category"], j["category"]) for r, j in rows if r["model_category"] != j["category"])
    out = {"class_run": cr, "n": len(rows), "agreement": rate(rows), "agreement_weighted_by_claims": rate(rows, True),
           "agreement_unambiguous": rate([(r, j) for r, j in rows if not j.get("ambiguous")]),
           "ambiguous": sum(bool(j.get("ambiguous")) for _, j in rows),
           "per_category": per_cat,
           "confusions": [{"model": a, "judge": b, "n": n} for (a, b), n in confusion.most_common()]}
    sec = OUT / "second_judge.jsonl"
    if sec.exists():
        sj = {r["id"]: r["category"] for r in read_jsonl(sec)}
        both = [i for i in sj if i in judged]
        out["second_judge"] = {"n": len(both), "agreement": round(sum(sj[i] == judged[i]["category"] for i in both) / len(both), 3)}
    (REPORTS / "context_eval.json").write_text(json.dumps(out, indent=2))
    print(json.dumps({k: out[k] for k in ("n", "agreement", "agreement_weighted_by_claims", "ambiguous")}, indent=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["sample", "score"])
    ap.add_argument("--per-category", type=int, default=10)
    a = ap.parse_args()
    sample(a.per_category) if a.step == "sample" else score()


if __name__ == "__main__":
    main()
