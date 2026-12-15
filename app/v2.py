"""locx demo v2: where are human proteins in the cell, and how do we know?

Overview (pipeline funnel and verdict split); Explore: Conflicts, Curation gaps and Proteins (one picker; tabs
Locations, Conditions, Network, Timeline from app/graphs.py); Quality; Knowledge graph (Schema, Ontology). Every table
of assertions opens the selected one in place: its sentences grouped by independent author group next to the GOA rows,
or its provenance graph (author groups -> papers -> claims -> assertion -> GOA, with the extraction run). GOA evidence
is shown with ECO's labels and the GO guide's categories (locx/evidence.py, app/evidence_ui.py). Live SPARQL against
Fuseki; every query is in queries/ and listed at the bottom of each page.

  make demo   # streamlit run app/v2.py on 127.0.0.1:8501
"""
import html
import re
from collections import defaultdict
from types import SimpleNamespace

import altair as alt
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

import data as D
import evidence_ui as EV
import graphs as G
import provenance_view as P
import schema_view as SV

st.set_page_config(page_title="locx — protein localization claims", layout="wide", initial_sidebar_state="collapsed")

# verdict colours: dataviz reference palette, categorical slots in fixed order (always shown with the name); a
# context-specific outcome is a light tint of its context-free counterpart (same family, the label tells them apart)
COLOR = {"Consistent": "#2a78d6", "Refinement": "#eb6834", "ContextSpecificRefinement": "#f5b393",
         "Novel": "#1baf7a", "ContextSpecificNovel": "#94dbbf", "Conflicting": "#eda100",
         "ContextSpecificConflict": "#f7d37c", "Controversial": "#6250d6", "Uninformative": "#e87ba4", "Error": "#008300",
         "GOA only": "#a8a7a1"}
LIGHT = {"ContextSpecificRefinement", "ContextSpecificNovel", "ContextSpecificConflict", "GOA only"}   # dark text on these
VERDICT_HELP = {
    "Consistent": "GOA has the same location, or a more specific one, for this protein",
    "Refinement": "the papers name a more specific location than GOA has, as a general statement",
    "ContextSpecificRefinement": "the papers name a more specific location than GOA has, under a condition",
    "Novel": "nothing in GOA along this location's lineage, stated without context: a candidate curation gap",
    "ContextSpecificNovel": "nothing in GOA along this location's lineage, reported under a condition",
    "Controversial": "GOA has rows on both sides (located and NOT located): the curated literature disagrees, and these "
                     "papers side with one camp",
    "Conflicting": "GOA says the opposite (present vs NOT), has no row that agrees, and the papers state no context",
    "ContextSpecificConflict": "GOA says the opposite, but the papers state the condition under which it holds: not a "
                               "contradiction of GOA's general statement",
    "Uninformative": "the location is too generic to compare",
    "Error": "no valid claim behind it (sanity check)",
    "GOA only": "curated in GOA, but no claim in our abstracts",
}
VLABEL = D.VLABEL
for _k, _v in VLABEL.items():   # look-ups work by local name or by display label
    COLOR[_v], VERDICT_HELP[_v] = COLOR[_k], VERDICT_HELP[_k]
LIGHT |= {VLABEL[k] for k in LIGHT if k in VLABEL}
KIND_HELP = {"no context": "the papers state no condition",
             "with context": "the papers state a condition (stimulus, stress, perturbation, disease, cancer cells, cell-cycle "
                        "phase ...)"}
PERTURBATION_HELP = ("every paper behind it states a perturbation (knockdown, mutant, inhibitor ...): the location of an "
                     "altered protein")
QUALIFIER_HELP = ("GOA has a NOT row here whose relation is not a location (e.g. NOT is active in): not counted as a "
                  "conflict")
PUBMED = "https://pubmed.ncbi.nlm.nih.gov/"
UNIPROT = "https://www.uniprot.org/uniprotkb/"


# --- helpers -----------------------------------------------------------------------------------------
@st.cache_data(ttl=3600, show_spinner=False)
def _cached(fn_name, *args):
    return getattr(D, fn_name)(*args)


def cached(fn_name, *args):
    """Run (or reuse) one data query and record it for the "SPARQL behind this page" section."""
    res = _cached(fn_name, *args)
    if isinstance(res, tuple) and len(res) == 3 and isinstance(res[1], str) and res[1]:
        log = st.session_state.setdefault("_page_queries", [])
        if all(q != res[1] for _, _, q, _ in log):
            log.append((fn_name, len(res[0]) if hasattr(res[0], "__len__") else 0, res[1], res[2]))
    return res


def sparql(*items):
    """Kept for the pages that pass their query results; every query is listed at the bottom of the page."""
    return


def queries_footer():
    """Every SPARQL query the page ran, in the order it ran, with its rows and time (from the first run; later
    visits reuse the cached result)."""
    log = st.session_state.get("_page_queries", [])
    if not log:
        return
    st.divider()
    st.subheader("SPARQL behind this page")
    st.caption(f"{len(log)} quer{'y' if len(log) == 1 else 'ies'} against Fuseki, each naming its graphs. The files are "
               "in `queries/`.")
    for fn, n, q, secs in log:
        with st.expander(f"{fn.replace('_', ' ')} · {n:,} rows · {secs:.2f} s"):
            st.code(q, language="sparql")


def vname(iri):
    return D.local(iri) if iri else ""


def vlabel(verdict):
    """Display name of an outcome ('ContextSpecificConflict' -> 'Context-specific conflict')."""
    return VLABEL.get(verdict, verdict)


def chip(verdict, text=None):
    c = COLOR.get(verdict, "#8b8a85")
    ink = "#0b0b0b" if verdict in LIGHT else "#fff"
    return (f"<span style='background:{c};color:{ink};padding:1px 8px;border-radius:10px;font-size:0.85em'>"
            f"{html.escape(text or vlabel(verdict))}</span>")


def kind_badge(kind):
    return (f"<span title='{html.escape(KIND_HELP[kind])}' style='font-size:0.6em;border:1px solid #8b8a85;"
            f"border-radius:4px;padding:1px 6px;color:#52514e'>{html.escape(kind)}</span>")


def mark(sentence, terms):
    out = html.escape(G.clean(sentence))
    for t in sorted({t for t in terms if t}, key=len, reverse=True):
        out = re.sub(f"(?i)({re.escape(html.escape(t))})", r"<mark>\1</mark>", out)
    return out


@st.cache_data(ttl=3600, show_spinner="Loading assertions …")
def assertions_df():
    rows, q, s = D.assertions_all()
    df = pd.DataFrame(rows)
    df["key"] = df["a"].map(D.local)
    df["acc"] = df["protein"].map(D.local)
    df["verdict"] = df["verdict"].map(vname)
    df["polarity"] = df["polarity"].map(lambda x: vname(x).lower())
    for c in ("nPapers", "nGroups", "nFinding"):
        df[c] = df[c].astype(int)
    for c in ("yearFirst", "yearLast"):
        df[c] = pd.to_numeric(df.get(c), errors="coerce")
    df["evidence"] = df.get("evidence", pd.Series(dtype=str)).fillna("")      # strongest GOA evidence group
    df["samePaper"] = df.get("samePaper", pd.Series(dtype=str)).eq("true")    # GOA cites a supporting paper
    return df, q, s


def protein_options():
    plist, q, s = cached("proteins")
    return {D.local(p["protein"]): p for p in plist}, (plist, q, s)


def protein_picker(label, key):
    opts, res = protein_options()
    default = st.session_state.get("protein") or next((a for a, p in opts.items() if p["symbol"] == "IGF1R"), next(iter(opts)))
    keys = list(opts)
    acc = st.selectbox(label, keys, index=keys.index(default) if default in opts else 0, key=f"{key}_{default}",
                       format_func=lambda a: f"{opts[a]['symbol']} · {opts[a].get('name', '')} ({opts[a]['assertions']} assertions)")
    if acc != st.session_state.get("protein"):
        st.session_state["protein"] = acc
    return acc, opts, res


def sidebar():
    with st.sidebar:
        st.markdown("### locx")
        st.caption("Protein localization claims from PubMed abstracts, with provenance, compared with GOA.")
        run = cached("run_info")[0]
        if run:
            r = run[0]
            st.caption(f"**Data:** run `{D.local(r['run'])}` · {r['model'].split('/')[-1]} on vLLM · prompt "
                       f"{r['promptVersion']} · temperature {r['temperature']}")


# --- Home --------------------------------------------------------------------------------------------
def home():
    st.title("Where are human proteins in the cell, and how do we know?")
    vc = {vname(r["verdict"]): int(r["assertions"]) for r in cached("verdict_distribution")[0]}
    n_assertions = sum(vc.values())
    corpus = cached("corpus_size")
    cnt = cached("run_counts")
    run = cached("run_info")[0]
    n_papers = next(int(r["papers"]) for r in corpus[0] if r["tier"] == "silver_or_discovery")
    c = cnt[0][0]
    model = run[0]["model"].split("/")[-1] if run else "a local LLM"
    st.markdown(f"A local LLM (**{model}**) read PubMed abstracts and pulled out every sentence that places a human "
                "protein somewhere in the cell. Each claim is tied to UniProt and Gene Ontology, stored with its paper, "
                "sentence and authors as RDF, counted across **independent author groups**, and compared with what "
                "curators recorded in GOA. Claims that state a condition (a stimulus, a perturbation, a disease, cancer "
                "cells ...) make their own assertions, so a finding under a condition is never counted as contradicting "
                "GOA.")

    # funnel
    stages = [("Abstracts read", n_papers, "silver + discovery tiers in the papers graph"),
              ("Abstracts with a claim", int(c["papers"]), "abstracts with at least one localization claim"),
              ("Claims", int(c["mentions"]), "one per (sentence, protein, location)"),
              ("Valid", int(c["valid"]), "grounded to UniProt + GO and passed validation (Python + SHACL)"),
              ("Assertions", n_assertions, "unique protein + location + present/absent + with or without a condition, "
                                           "merged over papers")]
    cols = st.columns(len(stages))
    for col, (label, value, helptext) in zip(cols, stages):
        col.metric(label, f"{value:,}", help=helptext, border=True)

    # verdict split
    vdf = pd.DataFrame([{"verdict": vlabel(v), "assertions": vc.get(v, 0), "share": vc.get(v, 0) / n_assertions,
                         "meaning": VERDICT_HELP[v], "ink": "#0b0b0b" if v in LIGHT else "#ffffff"}
                        for v in D.VERDICTS if vc.get(v, 0)])
    vc = {vlabel(k): n for k, n in vc.items()}
    st.markdown("**How the assertions compare with GOA**")
    vdf["order"] = range(len(vdf))
    vdf["end"] = vdf["share"].cumsum()
    vdf["mid"] = vdf["end"] - vdf["share"] / 2
    vdf["text"] = [f"{v} {s:.0%}" if s >= 0.07 else "" for v, s in zip(vdf["verdict"], vdf["share"])]
    base = alt.Chart(vdf)
    bar = base.mark_bar(height=38).encode(
        x=alt.X("share:Q", stack="zero", axis=None, scale=alt.Scale(domain=[0, 1])),
        color=alt.Color("verdict:N", scale=alt.Scale(domain=list(vdf["verdict"]), range=[COLOR[v] for v in vdf["verdict"]]),
                        legend=None),
        order=alt.Order("order:Q"),
        tooltip=["verdict", alt.Tooltip("assertions:Q", format=","), alt.Tooltip("share:Q", format=".0%"), "meaning"])
    txt = base.mark_text(fontSize=12, fontWeight="bold").encode(x="mid:Q", text="text:N",
                                                                color=alt.Color("ink:N", scale=None))
    st.altair_chart((bar + txt).properties(height=44), width="stretch")
    st.markdown("<div style='display:flex;flex-wrap:wrap;gap:6px 18px;font-size:0.85em;color:#52514e'>" + "".join(
        f"<span title='{html.escape(VERDICT_HELP[v])}'><span style='display:inline-block;width:10px;height:10px;"
        f"border-radius:2px;background:{COLOR[v]};margin-right:5px'></span><b>{v}</b> {vc.get(v, 0):,} · "
        f"{html.escape(VERDICT_HELP[v])}</span>" for v in vdf["verdict"]) + "</div>", unsafe_allow_html=True)



# --- Claim view (shared by every table of assertions) -------------------------------------------------
def selected_claim(df, ev, ns):
    """The assertion key to show under a selectable table. A new row selection wins; otherwise keep what the
    'opposite claim' button set. Rows without a key (GOA only) give ''."""
    rows = ev.selection.rows if ev and ev.selection else []
    picked = df.iloc[rows[0]]["key"] if rows else None
    if picked != st.session_state.get(f"_picked_{ns}"):
        st.session_state[f"_picked_{ns}"] = picked
        st.session_state[f"claim_{ns}"] = picked
    return st.session_state.get(f"claim_{ns}")


def claim_view(key, ns, opposite_label="Opposite"):
    """One assertion in place: header with verdict, context kind and badges, two short lines on support and on GOA,
    then tabs: its sentences with the GOA rows, the same statement with other contexts, the opposite statement, and
    the provenance graph."""
    info = cached("assertion", key)
    if not info[0]:
        st.warning(f"Assertion {key} not found.")
        return
    a = info[0][0]
    verdict = vname(a["verdict"])
    pol = vname(a["polarity"]).lower()
    kind = D.KIND_NAME[a.get("contextDependent") == "true"]
    st.markdown(f"### {html.escape(a['symbol'])} {'NOT ' if pol == 'absent' else ''}in {html.escape(a['label'])} &nbsp;"
                f"{chip(verdict)} &nbsp;{kind_badge(kind)}"
                + (f" &nbsp;<span style='font-size:0.6em'>GOA evidence {EV.badge(a['evidence'])}</span>"
                   if a.get("evidence") else "")
                + (" &nbsp;<span title='novel or refinement (or their context-specific forms), supported by at least two "
                   "independent author groups (locx:CurationGapCandidate, assigned by the reasoner)' style='font-size:0.6em;"
                   "border:1px solid #52514e;border-radius:4px;padding:1px 6px'>curation-gap candidate</span>"
                   if a.get("gap") == "true" else ""),
                unsafe_allow_html=True)
    np_, ng_ = int(a["nPapers"]), int(a["nGroups"])
    st.caption(f"**Papers:** {np_} paper{'s' * (np_ != 1)} from {ng_} independent author group{'s' * (ng_ != 1)}, "
               f"{a.get('yearFirst', '?')}–{a.get('yearLast', '?')} · own finding in {a['nFinding']}, background in "
               f"{a['nBackground']} · hedged in {a['nHedged']} · {kind}: {KIND_HELP[kind]}")
    st.caption(f"**Against GOA:** {vlabel(verdict)}, {VERDICT_HELP.get(verdict, '')}"
               + (f" · **perturbation only**: {PERTURBATION_HELP}" if a.get("perturbationOnly") == "true" else "")
               + (f" · **qualifier mismatch**: {QUALIFIER_HELP}" if a.get("qualifierMismatch") == "true" else "")
               + (" · GOA curators cited one of these papers" if a.get("sameAsGOA") == "true" else ""))
    fam = {D.local(r["a"]): r for r in cached("assertion_family", key)[0]}
    stem, _, suffix = D.split_key(key)
    same = [k for k in fam if D.split_key(k)[1] == pol and k != key]
    opp = [k for k in fam if D.split_key(k)[1] != pol]
    n_claims = lambda ks: sum(int(fam[k]["nClaims"]) for k in ks)   # noqa: E731
    tabs = st.tabs(["Sentences and GOA", f"Other contexts ({n_claims(same)} claims)",
                    f"{opposite_label} ({n_claims(opp)} claims)", "Provenance graph"],
                   key=f"claimtab_{ns}", on_change="rerun")
    views = [lambda: sentences_and_goa(key, ns), lambda: variants(same, fam, ns, "the same statement"),
             lambda: variants(opp, fam, ns, "the opposite statement"), lambda: provenance_graph(a, key, ns)]
    for tab, view in zip(tabs, views):
        if tab.open:
            with tab:
                view()


def variants(keys, fam, ns, what):
    """Other assertions of one statement (other context kinds or the other polarity): each with its verdict and
    counts, its sentences, and a button that opens it here."""
    if not keys:
        st.info(f"No claims make {what} with another context." if what == "the same statement"
                else f"No claims make {what}.")
        return
    order = {"no context": 0, "with context": 1}
    keys = sorted(keys, key=lambda k: (D.split_key(k)[1], order[D.kind_of(k)]))
    for k in keys:
        r = fam[k]
        v = vname(r["verdict"])
        pol = D.split_key(k)[1]
        st.markdown(f"**{'NOT there' if pol == 'absent' else 'there'}, {D.kind_of(k)}** &nbsp;{chip(v)} &nbsp;"
                    f"<span style='color:#52514e;font-size:0.9em'>{r['nClaims']} claims · {r['nPapers']} papers · "
                    f"{r['nGroups']} independent groups</span>", unsafe_allow_html=True)
        if st.button("Open this one", key=f"openvar_{ns}_{k}", type="tertiary", icon=":material/open_in_full:"):
            st.session_state[f"claim_{ns}"] = k
            st.rerun()
        with st.expander("Sentences", expanded=len(keys) == 1):
            paper_sentences(k, f"{ns}_var")


def sentences_and_goa(key, ns):
    goa_table(key)
    paper_sentences(key, ns)


@st.cache_resource(show_spinner=False)
def go_code_of():
    """ECO term IRI -> GO evidence code(s) (IDA, EXP ...), the inverse of ECO's default mapping (official release)."""
    from locx.kg import releases
    inv = defaultdict(set)
    for code, iri in releases.eco_for_go_codes().items():
        inv[iri].add(code)
    return {iri: "/".join(sorted(c)) for iri, c in inv.items()}


def goa_table(key):
    mine = {D.local(m["paper"]) for m in P.merge_mentions(cached("assertion_mentions", key)[0])}
    g_rows = cached("provenance_goa", key)[0]
    st.markdown("**What curators say (GOA)**: rows along this location's lineage")
    if not g_rows:
        st.write("GOA has nothing along this location's lineage for this protein.")
        return
    agg = defaultdict(lambda: {"ev": set(), "src": set(), "ctx": defaultdict(set), "ours": set(), "rows": set()})
    codes = go_code_of()
    for g in g_rows:
        e = agg[(g["label"], {"same": "same term", "narrower": "more specific", "broader": "broader"}[g["link"]],
                 "NOT" if g["negated"] == "true" else "")]
        e["ev"].add((g["evidence"], g.get("evGroup", "")))
        e["rows"].add((codes.get(g.get("eco"), "?"), (g.get("date") or "")[:4]))   # GO code and year of each GOA row
        if g.get("source") and "pubmed" in g["source"]:
            e["src"].add(D.local(g["source"]))
        if g.get("context"):   # a GOA context: its parts all hold together
            e["ctx"][g["context"]].add(f"{g['contextRelation']} {g.get('contextTermLabel') or D.curie(g['contextTerm'])}")
            if g.get("ourLink"):   # a cell type / tissue grounded from our claims relates to this context
                e["ours"] |= set(g["ourLink"].split(", "))
    gdf = pd.DataFrame([{"GOA term": k[0], "vs paper": k[1], "NOT": k[2],
                         "strongest evidence": EV.LABEL.get(next(iter(EV.groups_of(v["ev"])), ""), ""),
                         "GO codes (year)": "; ".join(f"{c} {y}".strip() for c, y in sorted(v["rows"], key=lambda r: r[1])),
                         "context": " | ".join(sorted({" and ".join(sorted(p)) for p in v["ctx"].values()})),
                         "matches our context": ", ".join(sorted(v["ours"])),
                         "also ours": len(v["src"] & mine)} for k, v in agg.items()])
    st.dataframe(gdf.sort_values(["vs paper", "also ours"], ascending=[False, False]), hide_index=True,
                 width="stretch", column_config={
                     "strongest evidence": st.column_config.TextColumn("strongest evidence", help="strongest GO "
                                                                       "evidence category among the row's ECO codes: "
                                                                       "experimental > high-throughput > author "
                                                                       "statement > curator > computational > electronic"),
                     "GO codes (year)": st.column_config.TextColumn("GO codes (year)", help="each GOA row's GO evidence "
                                                                     "code (IDA direct assay, EXP experiment, IEA "
                                                                     "electronic ...) and the year GOA dates it (when it "
                                                                     "was made or last reviewed)"),
                     "context": st.column_config.TextColumn("context", help="where or when the GOA annotation holds "
                                                             "(GO's annotation extension): an RO relation and a term, "
                                                             "e.g. part of CL:0000540 (neuron); | separates alternatives"),
                     "matches our context": st.column_config.TextColumn("matches our context", help="a cell type or "
                                                                         "tissue grounded from the papers' sentences (CL / "
                                                                         "UBERON) is the same as GOA's context term, or GOA's "
                                                                         "is narrower or broader (is_a / part_of)"),
                     "also ours": st.column_config.NumberColumn("also in our papers", help="GOA-cited papers that "
                                                                "are also among this assertion's supporting papers")})


def paper_sentences(key, ns):
    """The assertion's sentences grouped by independent author group, 8 papers first, then more on request."""
    mentions = P.merge_mentions(cached("assertion_mentions", key)[0])
    groups = P.author_groups(mentions, cached("provenance_authors", key)[0])
    by_paper = defaultdict(list)
    for m in mentions:
        by_paper[m["paper"]].append(m)
    st.markdown(f"**What the papers say**: {len(mentions)} sentence{'s' * (len(mentions) != 1)}, grouped by "
                "independent author group")
    limit = st.session_state.get(f"more_{ns}_{key}", 8)
    shown = 0
    for gi, (g, papers, link, _) in enumerate(groups, 1):
        if shown >= limit:
            break
        linked = ", ".join(nm for nm, _ in link[:4])
        st.markdown(f"<div style='margin-top:10px;color:#52514e;font-size:0.9em'><b>Author group {gi}</b> · "
                    f"{len(papers)} paper{'s' if len(papers) > 1 else ''}"
                    f"{' · linked by ' + html.escape(linked) if linked else ''}</div>", unsafe_allow_html=True)
        for pp in papers:
            if shown >= limit:
                break
            shown += 1
            for m in by_paper[pp]:
                pmid = D.local(m["paper"])
                meta = [vname(m.get("sourceType")).lower() + (", hedged" if vname(m.get("certainty")) == "Hedged"
                                                               else ", stated")]
                meta += [x for x in (m.get("method"), m.get("organism")) if x and x != "not_stated"]
                for text, c in sorted(m["cells"].items()):   # cell source, its category and grounded terms
                    terms = ", ".join(f"{lbl} ({D.curie(t)})" if lbl else D.curie(t) for t, lbl in sorted(c["terms"].items()))
                    meta.append(f"{text} ({c['category']}" + (f" → {terms}" if terms else "") + ")")
                if m["conditions"]:
                    meta.append("condition: " + "; ".join(
                        f"{t} ({m['conditionCategories'][t]})" if m["conditionCategories"].get(t) else t
                        for t in sorted(m["conditions"])))
                st.markdown(
                    f"<div style='border-left:3px solid #c3c2b7;padding:2px 0 2px 10px;margin:6px 0;max-width:900px'>"
                    f"{mark(m['sentence'], m['marks'])}<br><small><a href='{PUBMED}{pmid}/' target='_blank'>PMID {pmid}</a>"
                    f" · {html.escape(m.get('year', '?'))} · <i>{html.escape((m.get('journal') or '')[:60])}</i> · "
                    f"{html.escape(' · '.join(meta))}</small></div>", unsafe_allow_html=True)
            G.abstract_popover(CTX, pmid, [x["sentence"] for x in by_paper[pp]], key=f"ev_{ns}_{key}")
    n_papers = sum(len(pp) for _, pp, _, _ in groups)
    if shown < n_papers and st.button(f"Show more ({n_papers - shown} more papers)", key=f"morebtn_{ns}_{key}"):
        st.session_state[f"more_{ns}_{key}"] = limit + 20
        st.rerun()


def provenance_graph(a, key, ns):
    """Papers (boxed by independent author group) -> claims -> the merged assertion -> GOA rows, with the run (PROV-O)."""
    n = st.slider("Papers shown", 2, 40, 10, key=f"provn_{ns}")
    ms = cached("assertion_mentions", key)
    au = cached("provenance_authors", key)
    goa = cached("provenance_goa", key)
    run = cached("run_info")
    html_, height, stats = P.build(a, ms[0], au[0], goa[0], run[0][0] if run[0] else None, n, COLOR,
                                   abstract_fn=lambda pm: (cached("abstract", pm)[0] or [None])[0])
    st.caption(f"Papers (boxed by independent author group) → their claims → this assertion → the GOA rows it was "
               f"compared with; the extraction run on top. Showing {stats['papers_shown']} of "
               f"{stats['papers_shown'] + stats['papers_hidden']} papers in {stats['groups_shown']} of {stats['groups']} "
               "author groups, largest first. Click a claim to read its abstract under the graph.")
    components.html(html_, height=int(height) + 24, scrolling=False)


def claim_table(df, ns, column_config, height=360, opposite_label="Opposite"):
    """A selectable table of assertions (column 'key' hidden); the selected one opens below it."""
    ev = st.dataframe(df.drop(columns=["key"]), hide_index=True, width="stretch", on_select="rerun",
                      selection_mode="single-row", key=f"tbl_{ns}_{abs(hash(tuple(df['key'])))}", height=height,
                      column_config=column_config)
    key = selected_claim(df, ev, ns)
    if key:
        st.divider()
        claim_view(key, ns, opposite_label)
    else:
        st.caption("Select a row to read its sentences and GOA rows here.")
    return key


# --- Proteins ----------------------------------------------------------------------------------------
NO_SLIM = "(no slim term)"


def slim_toggle():
    """Shared toggle: show GO terms as stated (default) or grouped by the GO Consortium's goslim_agr."""
    return st.toggle("Group by GO slim (goslim_agr)", key="group_slim",
                     help="Locations are the GO terms as the papers state them. On: also show the GO slim terms above "
                          "each one (goslim_agr, the GO Consortium's 16-term subset for human and model organisms; "
                          "a term can belong to several).")


def slim_text(slim, term):
    return ", ".join(slim.get(term, [])) or NO_SLIM


def ev_text(evidence):
    """'experimental (direct assay evidence ...); electronic (...)': GO evidence categories, strongest first, with ECO's
    labels. evidence = (ECO label, category) pairs."""
    return "; ".join(f"{EV.LABEL.get(g, g)} ({', '.join(c)})" for g, c in EV.groups_of(evidence).items())


def goa_summary(goa):
    by = defaultdict(lambda: {"ev": set(), "not": False, "label": "", "src": set()})
    for g in goa:
        e = by[g["term"]]
        e["label"] = g["label"]
        e["ev"].add((g["evidence"], g.get("evGroup", "")))
        e["not"] |= g["negated"] == "true"
        if g.get("source"):
            e["src"].add(g["source"])
    return by


def proteins_page():
    acc, opts, _ = protein_picker("Protein", "prot")
    p = opts[acc]
    st.markdown(f"## {p['symbol']} <span style='font-weight:400;color:#8b8a85;font-size:0.6em'>{html.escape(p.get('name', ''))} · "
                f"<a href='{UNIPROT}{acc}' target='_blank'>{acc}</a></span>", unsafe_allow_html=True)
    tabs = st.tabs(["Locations", "Conditions", "Network", "Timeline"], key="protein_tab", on_change="rerun")
    views = [lambda: locations_tab(acc), lambda: G.conditions_tab(CTX, acc, opts, slim_toggle),
             lambda: G.network_tab(CTX, acc, opts), lambda: G.timeline_tab(CTX, acc, opts)]
    for tab, view in zip(tabs, views):
        if tab.open:   # only the open tab runs its queries
            with tab:
                view()


def locations_tab(acc):
    lit = cached("protein_literature", acc)[0]
    goa = cached("protein_goa", acc)[0]
    yr = cached("protein_years", acc)[0]
    curated = goa_summary(goa)
    group = slim_toggle()
    slim = cached("slims", tuple(sorted({x["term"] for x in lit} | set(curated))))[0] if group else {}
    years = defaultdict(dict)
    for r in yr:
        years[D.local(r["a"])][int(r["year"])] = int(r["papers"])
    all_years = [y for ys in years.values() for y in ys] or [2020]
    y0, y1 = min(all_years), max(all_years)
    vc = defaultdict(int)
    for x in lit:
        vc[vname(x["verdict"])] += 1
    lit_terms = {x["term"] for x in lit}
    goa_only = [t for t in curated if t not in lit_terms and not curated[t]["not"]]
    m = st.columns(6)
    m[0].metric("Locations in papers", len({x["term"] for x in lit if vname(x["polarity"]) == "Present"}), border=True)
    m[1].metric("Consistent", vc.get("Consistent", 0), help=VERDICT_HELP["Consistent"], border=True)
    for col, v in zip(m[2:5], ["Refinement", "Novel", "Conflicting"]):
        cs = {"Refinement": "ContextSpecificRefinement", "Novel": "ContextSpecificNovel",
              "Conflicting": "ContextSpecificConflict"}[v]
        col.metric(f"{v} + context-specific", f"{vc.get(v, 0)} + {vc.get(cs, 0)}",
                   help=f"{v}: {VERDICT_HELP[v]}. {vlabel(cs)}: {VERDICT_HELP[cs]}.", border=True)
    m[5].metric("GOA only", len(goa_only), help=VERDICT_HELP["GOA only"], border=True)

    rows = []
    for x in lit:
        k = D.local(x["a"])
        cd = curated.get(x["term"])
        rows.append({"key": k, "GO slim": slim_text(slim, x["term"]), "location": x["label"],
                     "claim": "present" if vname(x["polarity"]) == "Present" else "NOT (absent)",
                     "context": D.KIND_NAME[x.get("contextDependent") == "true"],
                     "verdict": vlabel(vname(x["verdict"])), "papers": int(x["nPapers"]), "groups": int(x["nGroups"]),
                     "timeline": [years[k].get(y, 0) for y in range(y0, y1 + 1)],
                     "GOA evidence": EV.LABEL.get(x.get("evidence"), ""),
                     "GOA (same term)": (("NOT " if cd["not"] else "") + ev_text(cd["ev"])) if cd else ""})
    for t in goa_only:
        cd = curated[t]
        rows.append({"key": "", "GO slim": slim_text(slim, t), "location": cd["label"], "claim": "", "context": "",
                     "verdict": "GOA only", "papers": 0, "groups": 0, "timeline": [0] * (y1 - y0 + 1),
                     "GOA evidence": EV.LABEL.get(next(iter(EV.groups_of(cd["ev"])), ""), ""),
                     "GOA (same term)": ev_text(cd["ev"])})
    if not rows:
        st.info("No assertions or GOA annotations for this protein.")
        return
    df = pd.DataFrame(rows)
    if group:
        df["_none"] = df["GO slim"].eq(NO_SLIM)
        df = df.sort_values(["_none", "GO slim", "papers"], ascending=[True, True, False]).drop(columns="_none")
    else:
        df = df.drop(columns="GO slim")
        df["_goa"] = df["verdict"].eq("GOA only")
        df = df.sort_values(["_goa", "papers"], ascending=[True, False]).drop(columns="_goa")
    df = df.reset_index(drop=True)

    st.markdown("Literature and curators side by side, one row per GO term as stated, with or without context"
                + (", grouped by GO slim" if group else "") + ". Select a row to read its sentences below.")
    styled = df.drop(columns=["key"]).style.map(
        lambda v: f"background-color: {COLOR.get(v, '#ffffff')}33" if v in COLOR else "", subset=["verdict"])
    ns = f"loc_{acc}"
    ev = st.dataframe(styled, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
                      key=f"profile_{acc}_{group}", height=min(38 + 35 * len(df), 420),
                      column_config={
                          "papers": st.column_config.ProgressColumn("papers", format="%d", min_value=0,
                                                                    max_value=max(int(df["papers"].max()), 1)),
                          "groups": st.column_config.NumberColumn("independent groups", format="%d"),
                          "timeline": st.column_config.BarChartColumn(f"papers per year {y0}–{y1}", y_min=0),
                          "GOA evidence": st.column_config.TextColumn("GOA evidence", help="strongest GO evidence among "
                                                                      "the GOA rows behind the verdict (experimental > "
                                                                      "high-throughput > author statement > curator > "
                                                                      "computational > electronic)"),
                          "GOA (same term)": st.column_config.TextColumn("GOA on the same term", help="evidence groups "
                                                                         "and codes of GOA rows on exactly this term"),
                          "context": st.column_config.TextColumn("context", help="; ".join(f"{k}: {h}" for k, h in
                                                                                        KIND_HELP.items()))})
    key = selected_claim(df, ev, ns)
    if key:
        st.divider()
        claim_view(key, ns)
    elif key == "":
        st.info("This location is curated in GOA but no abstract in our corpus states it.")


# --- Quality -----------------------------------------------------------------------------------------
ERROR_HELP = {   # plain meaning of the rubric's error types (reports/precision_rubric.md)
    "not_stated": ("Not stated", "The abstract never says this protein is (or is not) at this location: the location "
                   "belongs to another protein or process in the sentence, or the word is only part of a name."),
    "normalization": ("Wrong protein", "The name in the text was linked to the wrong human gene (ambiguous symbol, "
                      "family name, or a text fragment), so the claim is about the wrong protein."),
    "organism_nonhuman": ("Not a human protein", "The protein is bacterial, viral or from another species with no "
                          "human counterpart meant, but was linked to a human gene."),
    "location": ("Wrong location", "Right protein, but the GO term is not what the text says (a different or more "
                 "specific compartment)."),
    "polarity": ("Present / absent flipped", "Read as 'absent' when the text only says reduced or not observed, or "
                 "the other way round."),
}


def precision_errors(prec):
    """Quality page: what the wrong claims in the precision sample got wrong, in plain words, with examples."""
    a = prec["all"]
    errs = prec.get("errors", [])
    st.markdown("**What the wrong ones got wrong** (precision check)")
    st.caption(f"{a['n'] - a['correct']} of {a['n']} sampled claims were judged wrong "
               f"(rubric: reports/precision_rubric.md). One example per type; all of them below.")
    rows = []
    for k, n in sorted(prec["error_types"].items(), key=lambda kv: -kv[1]):
        name, help_ = ERROR_HELP.get(k, (k.replace("_", " "), ""))
        ex = next((e for e in errs if e["type"] == k), None)
        rows.append({"error": name, "claims": n, "share of wrong": round(100 * n / max(a["n"] - a["correct"], 1)),
                     "what it means": help_,
                     "example": (f"{ex['protein']} ('{ex['mention'].split(';')[0]}') {'NOT ' if ex['polarity'] == 'absent' else ''}"
                                 f"in {ex['location']}: {ex['reason']}") if ex else ""})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", row_height=72,
                 column_config={"share of wrong": st.column_config.ProgressColumn(format="%d%%", min_value=0, max_value=100),
                                "what it means": st.column_config.TextColumn(width="large"),
                                "example": st.column_config.TextColumn(width="large")})
    bv = prec.get("by_verdict", {})
    if bv:
        st.caption("Precision by verdict of the claim's assertion: " + " · ".join(
            f"{v} {x['correct']}/{x['n']} ({x['correct'] / x['n']:.0%})" for v, x in bv.items() if x["n"]))
    if errs:
        with st.expander(f"All {len(errs)} wrong claims with the judge's reason"):
            st.dataframe(pd.DataFrame([{"error": ERROR_HELP.get(e["type"], (e["type"],))[0], "protein": e["protein"],
                                        "mentioned as": e["mention"], "location": ("NOT " if e["polarity"] == "absent" else "")
                                        + e["location"], "verdict": e["verdict"], "reason": e["reason"],
                                        "PMID": f"{PUBMED}{e['pmid']}/"} for e in errs]),
                         hide_index=True, width="stretch",
                         column_config={"PMID": st.column_config.LinkColumn("PMID", display_text=r"https://pubmed\.ncbi\.nlm\.nih\.gov/(\d+)/"),
                                        "reason": st.column_config.TextColumn(width="large")})

def quality():
    st.title("How good is it?")
    st.caption("Live counts from Fuseki, plus the evaluation reports the pipeline wrote under reports/.")
    prec, silver, rdf = D.report("precision"), D.report("silver_eval"), D.report("rdf_stats")
    c = st.columns(4)
    if prec:
        a = prec["all"]
        c[0].metric("Precision (manual check)", f"{a['precision']:.0%}", help=f"{a['correct']}/{a['n']} sampled assertions "
                    f"judged correct by {', '.join(prec['judges'])}; 95% Wilson {a['wilson95'][0]:.0%}–{a['wilson95'][1]:.0%}",
                    border=True)
    if silver:
        c[1].metric("Recall vs GOA-cited abstracts", f"{silver['llm']['recall_hierarchical']:.0%}",
                    help="share of curated (protein, location) pairs from low-throughput experiments in the same abstracts "
                         "that the LLM found (same term or along its lineage). A lower bound: curators read full texts.",
                    border=True)
        c[2].metric("Agrees with GOA (LLM)", f"{silver['llm']['goa_agreement_hierarchical']:.0%}",
                    delta=f"co-occurrence baseline {silver['cooccurrence_baseline']['goa_agreement_hierarchical']:.0%}",
                    delta_color="off", border=True)
    if rdf:
        c[3].metric("Claims valid", f"{rdf['share_valid']:.1%}", help="grounded and passed the Python + SHACL validators",
                    border=True)
    left, right = st.columns(2)
    with left:
        if silver:
            st.markdown("**Recall on GOA-cited abstracts** (silver set)")
            rec = pd.DataFrame([
                {"method": "LLM", "recall": silver["llm"]["recall_hierarchical"]},
                {"method": "co-occurrence", "recall": silver["cooccurrence_baseline"]["recall_hierarchical"]},
                {"method": "ceiling", "recall": silver["coverage"]["hierarchical"]}])
            st.altair_chart(alt.Chart(rec).mark_bar(cornerRadiusEnd=4, height=22, color="#2a78d6").encode(
                x=alt.X("recall:Q", axis=alt.Axis(format="%"), scale=alt.Scale(domain=[0, 1]), title=None),
                y=alt.Y("method:N", sort=None, title=None, axis=alt.Axis(labelLimit=200)),
                tooltip=["method", alt.Tooltip("recall:Q", format=".1%")]).properties(height=120), width="stretch")
            st.caption(f"Ceiling: the curated protein and location are both among the abstract's candidates. "
                       f"The co-occurrence baseline pairs every protein with every location in a sentence: similar recall, but only "
                       f"{silver['cooccurrence_baseline']['goa_agreement_hierarchical']:.0%} of its pairs agree with GOA "
                       f"vs {silver['llm']['goa_agreement_hierarchical']:.0%} for the LLM. {silver['caveat']}")
    with right:
        flags = cached("error_flags")
        st.markdown("**Validator flags on claims** (live; some only warn)")
        fdf = pd.DataFrame([{"flag": f["flag"].replace("_", " "), "claims": int(f["mentions"])} for f in flags[0]])
        if len(fdf):
            st.altair_chart(alt.Chart(fdf).mark_bar(cornerRadiusEnd=4, height=16, color="#8b8a85").encode(
                x=alt.X("claims:Q", title=None), y=alt.Y("flag:N", sort="-x", title=None, axis=alt.Axis(labelLimit=260)),
                tooltip=["flag", alt.Tooltip("claims:Q", format=",")]).properties(height=28 * len(fdf)),
                width="stretch")
        if rdf:
            qf = rdf.get("quality_flags", {})
            st.caption(f"SHACL quality shapes: {qf.get('impossible_location', 0)} impossible locations (e.g. plant "
                       f"structures), {qf.get('too_generic', 0)} too generic. SHACL gate shapes conform: "
                       f"{rdf.get('gate_conforms')}.")
        syn = D.report("synonym_stats")
        run = cached("run_info")[0]
        if syn and run and run[0]["promptVersion"] == "v3":
            st.markdown("**Ambiguous protein names** (synonym layer)")
            st.caption(f"{syn['abstracts_with_alternative_readings']:,} abstracts contain a name that can mean several "
                       f"proteins; on {syn['claims_on_ambiguous_names']:,} claims the model chose another protein than "
                       f"the tagger's in {syn['share_alternative']:.0%}.")
    vj = D.report("verdicts")
    if vj and vj.get("goa_evidence_group_behind_verdict"):
        st.markdown("**How strong is the GOA evidence behind each verdict?**")
        NOGOA = "no GOA row behind the verdict"
        role = {"Consistent": "Consistent · agrees", "Refinement": "Refinement · agrees, paper more specific",
                "Conflicting": "Conflicting · disagrees", "Novel": "Novel · nothing in GOA",
                "Uninformative": "Uninformative · too generic"}
        gb = vj["goa_evidence_group_behind_verdict"]
        evd = []
        for v in role:
            tot = vj["verdicts"].get(v, 0)
            if not tot:
                continue
            counts = [(EV.LABEL[g], gb.get(v, {}).get(g, 0)) for g in EV.GROUPS]
            counts.append((NOGOA, tot - sum(n for _, n in counts)))
            for i, (lab, n) in enumerate(counts):
                if n:
                    evd.append({"verdict": role[v], "evidence": lab, "order": i, "assertions": n, "share": n / tot,
                                "text": f"{n / tot:.0%}" if n / tot >= 0.07 else ""})
        evd = pd.DataFrame(evd)
        dom = [EV.LABEL[g] for g in EV.GROUPS] + [NOGOA]
        rng_ = [EV.EV_COLOR[g] for g in EV.GROUPS] + ["#ebe8df"]
        y = alt.Y("verdict:N", sort=[role[v] for v in role], title=None, axis=alt.Axis(labelLimit=280, labelFontSize=12))
        bars = alt.Chart(evd).mark_bar(height={"band": 0.7}, stroke="#fcfcfb", strokeWidth=2).encode(
            x=alt.X("assertions:Q", stack="normalize", axis=alt.Axis(format="%", title=None)),
            y=y, color=alt.Color("evidence:N", scale=alt.Scale(domain=dom, range=rng_),
                                 legend=alt.Legend(orient="bottom", title=None, columns=4, labelLimit=260)),
            order=alt.Order("order:Q"),
            tooltip=["verdict", "evidence", alt.Tooltip("assertions:Q", format=","),
                     alt.Tooltip("share:Q", format=".1%", title="share of the verdict")])
        st.altair_chart(bars.properties(height={"step": 40}), width="stretch")
        st.caption("Each bar = one verdict; segments = the strongest GOA evidence among the GOA rows behind it (dark = "
                   "experimental … light = electronic); hover for counts and shares. Novel and Uninformative have no GOA row behind "
                   "them by definition.")
        up = vj.get("upgrade_candidates", {})
        st.caption(f"Strongest evidence group among the GOA rows behind the verdict. "
                   f"{sum(up.values()):,} Consistent/Refinement assertions have no experimental GOA evidence "
                   f"(literature could upgrade them); {vj.get('conflicting_with_experimental_goa', 0):,} of "
                   f"{vj['verdicts']['Conflicting']:,} conflicts are with experimental GOA. In "
                   f"{vj.get('curated_from_same_paper', 0):,} assertions GOA cites one of the supporting papers.")
    if prec:
        precision_errors(prec)
    sparql(flags)


CTX = SimpleNamespace(cached=cached, COLOR=COLOR, sparql=sparql, assertions=assertions_df)


def schema():
    SV.schema_page(CTX)


def ontology():
    SV.ontology_page(CTX)


# --- Explore: conflicts and curation gaps ------------------------------------------------------------
def search_filter(df, text):
    t = (text or "").strip().lower()
    return df if not t else df[df["protein"].str.lower().str.contains(t, regex=False)
                               | df["location"].str.lower().str.contains(t, regex=False)]


def kind_of_row(x):
    return D.KIND_NAME[x.get("contextDependent") == "true"]


def conflicts_page():
    st.title("Conflicts with GOA")
    rows, _, _ = cached("conflicts")
    if not rows:
        st.info("No conflicting assertions.")
        return
    df = pd.DataFrame([{"key": D.local(x["a"]), "outcome": x["outcome"], "protein": x["symbol"], "location": x["label"],
                        "claim": "NOT there" if vname(x["polarity"]) == "Absent" else "there",
                        "context": kind_of_row(x),
                        "perturbation only": "yes" if x.get("perturbationOnly") == "true" else "",
                        "GOA evidence": EV.LABEL.get(x.get("evidence", ""), ""),
                        "groups": int(x["nGroups"]), "papers": int(x["nPapers"])} for x in rows])
    n_conf = int((df["outcome"] == "Conflicting").sum())
    cs = df[df["outcome"] == "ContextSpecificConflict"]
    n_contro = int((df["outcome"] == "Controversial").sum())
    st.caption("GOA says the opposite of the papers (present vs NOT). A **conflict** is a context-free assertion: its "
               "papers state no condition. When they do (a stimulus, a perturbation, a disease, cancer cells ...), the "
               "assertion is a **context-specific conflict**: the papers say under which condition it holds, which does "
               "not contradict GOA's general statement. When GOA itself has rows on both sides (located and NOT "
               "located), the assertion is **controversial**: the curated literature disagrees.")
    c = st.columns(4)
    c[0].metric("Conflicts", f"{n_conf:,}", help=VERDICT_HELP["Conflicting"], border=True)
    c[1].metric("Context-specific conflicts", f"{len(cs):,}", help=VERDICT_HELP["ContextSpecificConflict"], border=True)
    c[2].metric("… of which perturbation only", f"{int((cs['perturbation only'] == 'yes').sum()):,}",
                help=PERTURBATION_HELP, border=True)
    c[3].metric("Controversial", f"{n_contro:,}", help=VERDICT_HELP["Controversial"], border=True)
    view = st.segmented_control("Show", ["Conflicts (no context)", "Context-specific conflicts", "Controversial"],
                                default="Conflicts (no context)", key="conflict_view", required=True)
    if view == "Controversial":
        out, drop, ns = df[df["outcome"] == "Controversial"], ["outcome", "perturbation only"], "conflicts_contro"
    elif view == "Context-specific conflicts":
        out, drop, ns = cs, ["outcome", "context"], "conflicts_ctx"
    else:
        out, drop, ns = df[df["outcome"] == "Conflicting"], ["outcome", "context", "perturbation only"], "conflicts"
    f = st.columns(2)
    evs = [e for e in [EV.LABEL[g] for g in EV.GROUPS] if e in set(out["GOA evidence"])]
    ev_sel = f[0].multiselect("GOA's strongest evidence", evs, default=evs)
    text = f[1].text_input("Search protein or location", placeholder="e.g. CTNNB1, nucleus")
    out = search_filter(out[out["GOA evidence"].isin(ev_sel)], text).drop(columns=drop).reset_index(drop=True)
    st.markdown(f"**{len(out):,}** shown, most independent author groups first")
    claim_table(out, ns, {
        "context": st.column_config.TextColumn("context", help="; ".join(f"{k}: {h}" for k, h in KIND_HELP.items())),
        "perturbation only": st.column_config.TextColumn("perturbation only", help=PERTURBATION_HELP),
        "GOA evidence": st.column_config.TextColumn("GOA evidence", help="strongest GO evidence among the GOA rows "
                                                    "behind the verdict"),
        "groups": st.column_config.NumberColumn("independent groups", format="%d")},
        opposite_label="Opposite" if view == "Controversial" else "Agree with GOA")


def gaps_page():
    st.title("Curation gaps")
    rows, _, _ = cached("curation_gaps")
    if not rows:
        st.info("No curation-gap candidates.")
        return
    df = pd.DataFrame([{"key": D.local(x["a"]), "protein": x["symbol"], "location": x["label"],
                        "claim": "NOT there" if vname(x["polarity"]) == "Absent" else "there",
                        "verdict": vlabel(vname(x["verdict"])), "context": kind_of_row(x),
                        "groups": int(x["nGroups"]), "own finding": int(x["nFinding"]),
                        "papers": int(x["nPapers"])} for x in rows])
    st.caption(f"{len(df):,} assertions the reasoner classed as curation-gap candidates: GOA does not have them (novel) "
               "or has only a broader term (refinement), as a general statement or under a condition "
               "(context-specific), and at least two independent author groups report them.")
    vc = df["verdict"].value_counts()
    outcomes = ["Novel", "Context-specific novel", "Refinement", "Context-specific refinement"]
    c = st.columns(5)
    for col, v in zip(c, outcomes):
        col.metric(v, f"{int(vc.get(v, 0)):,}", help=VERDICT_HELP[v], border=True)
    c[4].metric("5+ independent groups", f"{int((df['groups'] >= 5).sum()):,}", border=True)
    f1, f2, f3 = st.columns([3, 1.4, 2])
    verdicts = f1.multiselect("Verdict", outcomes, default=outcomes)
    min_groups = f2.number_input("At least … groups", min_value=2, max_value=int(df["groups"].max()), value=2)
    text = f3.text_input("Search protein or location", placeholder="e.g. TFEB, lysosome")
    out = search_filter(df[df["verdict"].isin(verdicts) & (df["groups"] >= min_groups)], text).reset_index(drop=True)
    st.markdown(f"**{len(out):,}** of {len(df):,} shown, most independent author groups first")
    claim_table(out, "gaps", {
        "verdict": st.column_config.TextColumn("verdict", help="; ".join(f"{v}: {VERDICT_HELP[v]}" for v in outcomes)),
        "context": st.column_config.TextColumn("context", help="; ".join(f"{k}: {h}" for k, h in KIND_HELP.items())),
        "groups": st.column_config.NumberColumn("independent groups", format="%d"),
        "own finding": st.column_config.NumberColumn("own finding", format="%d", help="papers that state it as their "
                                                     "own result, not as background")})


PAGES = {
    "home": st.Page(home, title="Overview", default=True),
    "conflicts": st.Page(conflicts_page, title="Conflicts", url_path="conflicts"),
    "gaps": st.Page(gaps_page, title="Curation gaps", url_path="gaps"),
    "proteins": st.Page(proteins_page, title="Proteins", url_path="proteins"),
    "quality": st.Page(quality, title="Quality", url_path="quality"),
    "schema": st.Page(schema, title="Schema", url_path="schema"),
    "ontology": st.Page(ontology, title="Ontology", url_path="ontology"),
}
SECTIONS = {"": ["home"], "Explore": ["conflicts", "gaps", "proteins"], "Quality": ["quality"],
            "Knowledge graph": ["schema", "ontology"]}
st.session_state["_page_queries"] = []   # filled by cached() while the page runs
if "_test_page" in st.session_state:   # used by app/check_demo.py (AppTest cannot switch to function pages)
    sidebar()
    globals()[st.session_state["_test_page"]]()
else:
    nav = st.navigation({sec: [PAGES[k] for k in ks] for sec, ks in SECTIONS.items()}, position="top")
    sidebar()
    nav.run()
queries_footer()
