"""The locx ontology in WebVOWL (interactive graph of classes and properties), for the demo's Ontology page.

  python scripts/webvowl.py      # -> data/webvowl/locx.json (VOWL JSON), data/webvowl/locx_webvowl.html (one page)

1. The ontology without its owl:imports (GO, ECO, RO, UniProt core would add some 50,000 classes); the outside classes
   and properties it uses still appear, as external nodes.
2. OWL2VOWL converts it to VOWL JSON.
3. One self-contained page: WebVOWL's release files inlined, plus a few lines that answer WebVOWL's request for its
   ontology file with the locx JSON (WebVOWL itself is unchanged). The Google font import in WebVOWL's CSS is left out,
   so the page makes no outside requests.

Tools: OWL2VOWL c6331c4 and WebVOWL 28e7dd9 (1.1.7), built once from source by scripts/build_webvowl_tools.sh.
"""
import json
from collections import Counter
import re
import subprocess
import sys
from pathlib import Path

import rdflib
from rdflib.namespace import OWL

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from locx import ontology as O   # noqa: E402
from locx.config import DATA, RAW   # noqa: E402

TOOLS = RAW / "tools"
JAR = TOOLS / "OWL2VOWL" / "target" / "OWL2VOWL-0.3.7-shaded.jar"
DEPLOY = TOOLS / "WebVOWL" / "deploy"
OUT = DATA / "webvowl"
MM = Path.home() / ".local" / "bin" / "micromamba"


def without_imports() -> Path:
    g = rdflib.Graph()
    g.parse(O.PATH)
    n = len(list(g.triples((None, OWL.imports, None))))
    g.remove((None, OWL.imports, None))
    path = OUT / "locx_noimports.ttl"
    g.serialize(path, format="turtle")
    print(f"[webvowl] ontology without its {n} imports: {len(g):,} triples -> {path.relative_to(DATA.parent)}")
    return path


def convert(ttl: Path) -> Path:
    out = OUT / "locx.json"
    r = subprocess.run([str(MM), "run", "-n", "locx-vowl", "java", "-jar", str(JAR), "-file", str(ttl),
                        "-output", str(out)], capture_output=True, text=True)
    if r.returncode or not out.exists():
        sys.exit(f"[webvowl] OWL2VOWL failed:\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")
    d = json.loads(out.read_text())
    # OWL2VOWL calls a term external unless its IRI starts with the ontology IRI (http://example.org/locx/ontology);
    # our terms live in the locx namespace (http://example.org/locx/), so unmark those
    ns, fixed = str(O.expand("locx:")), 0
    for a in d["classAttribute"] + d["propertyAttribute"]:
        if a.get("iri", "").startswith(ns) and "external" in a.get("attributes", []):
            a["attributes"].remove("external")
            fixed += 1
    out.write_text(json.dumps(d, ensure_ascii=False))
    print(f"[webvowl] {fixed} locx terms unmarked as external")
    kinds = Counter(c["type"] for c in d["class"]) + Counter(p["type"] for p in d["property"])
    print(f"[webvowl] VOWL JSON: {len(d['class'])} nodes, {len(d['property'])} edges ("
          + ", ".join(f"{k} {n}" for k, n in kinds.most_common()) + f") -> {out.relative_to(DATA.parent)}")
    return out


def page(vowl: Path) -> Path:
    html = (DEPLOY / "index.html").read_text(encoding="utf-8")

    def css(m):
        text = (DEPLOY / m.group(1)).read_text(encoding="utf-8")
        text = re.sub(r"@import\s+url\([^)]*fonts\.googleapis[^)]*\)\s*;?", "", text)
        return f"<style>\n{text}\n</style>"

    def js(m):
        text = (DEPLOY / m.group(1)).read_text(encoding="utf-8").replace("</script", "<\\/script")
        out = f"<script>\n{text}\n</script>"
        if m.group(1).endswith("d3.min.js"):   # right after d3: hand WebVOWL the locx JSON for its ontology file
            data = json.dumps(vowl.read_text(encoding="utf-8")).replace("</", "<\\/")
            out += ("\n<script>\n(function () {\n"
                    f"  var LOCX = {data};\n"
                    "  var xhr = d3.xhr;\n"
                    "  d3.xhr = function (url, mime, callback) {\n"
                    "    if (/data\\/[^\\/]*\\.json$/.test(url) && typeof callback === 'function') {\n"
                    "      setTimeout(function () { callback(null, { responseText: LOCX }); }, 0);\n"
                    "      return;\n"
                    "    }\n"
                    "    return xhr.apply(this, arguments);\n"
                    "  };\n"
                    "})();\n</script>")
        return out
    html, n_css = re.subn(r'<link rel="stylesheet" type="text/css" href="(css/[^"]+)"\s*/>', css, html)
    html, n_js = re.subn(r'<script src="(js/[^"]+)"></script>', js, html)
    html = re.sub(r'<link rel="icon"[^>]*>', "", html)
    if (n_css, n_js) != (2, 3):
        sys.exit(f"[webvowl] unexpected WebVOWL index.html: {n_css} stylesheets, {n_js} scripts")
    out = OUT / "locx_webvowl.html"
    out.write_text(html, encoding="utf-8")
    print(f"[webvowl] page: {out.stat().st_size / 1e6:.1f} MB -> {out.relative_to(DATA.parent)}")
    return out


def main():
    for p in (JAR, DEPLOY / "index.html"):
        if not p.exists():
            sys.exit(f"[webvowl] missing {p}; run scripts/build_webvowl_tools.sh first")
    OUT.mkdir(parents=True, exist_ok=True)
    page(convert(without_imports()))


if __name__ == "__main__":
    main()
