# Find shared entities: organizations that are both an AA-institution and a COI-company (matched through ROR or names).
import json
import re
import unicodedata
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
NET = DATA / "institution_company_network.csv"
INP = DATA / "build_inputs"
COI = INP / "final_dataset.csv"
MERGE = INP / "company_name_merges.csv"
AA = INP / "openalex_affiliations.csv"
ROR = INP / "v1.72-2025-10-06-ror-data.json"
OUT = DATA / "shared_entities"
N = "O-NORM_new"


def read(p):
    return pd.read_csv(p, dtype=str, keep_default_na=False)


def full_id(r):
    r = r.strip()
    return r if not r or r.startswith("https://") else f"https://ror.org/{r}"


def fold(s):
    """Case, accents and punctuation ignored (letters of every script and digits kept)."""
    s = "".join(ch for ch in unicodedata.normalize("NFKD", s) if unicodedata.category(ch) != "Mn")
    f = re.sub(r"[\W_]", "", s.casefold())
    return f or s.casefold()


def name_fold(s):
    """fold() after removing one trailing "(...)" (country, address, acronym)."""
    return fold(re.sub(r"\s*\([^()]*\)\s*$", "", s.strip()) or s)


def main():
    OUT.mkdir(exist_ok=True)
    ror = {x["id"]: (x["name"], (x.get("country") or {}).get("country_name") or "") for x in json.load(open(ROR, encoding="utf-8"))}
    def bare(c):                       # ROR writes "The Netherlands" as the record country but "(Netherlands)" in names
        return re.sub(r"^the\s+", "", c.strip().lower())

    countries = {bare(c) for _, c in ror.values() if c}

    def strip_country(name, country=None):
        """Remove a trailing "(<country>)": the record's own country, or (fallback, or when ROR writes the country
        differently in the name) any country name of the ROR dump."""
        m = re.match(r"^(.*?)\s*\(([^()]*)\)\s*$", name)
        if m and (bare(m.group(2)) == bare(country or "") or bare(m.group(2)) in countries):
            return m.group(1).strip()
        return name.strip()

    def ror_key(rid, fallback_name=""):
        if rid in ror:
            return strip_country(*ror[rid])
        return strip_country(fallback_name) if fallback_name else ""

    net = read(NET)
    inst_papers = net.groupby("institution").pmcid.nunique()
    comp_papers = net.groupby(N).pmcid.nunique()

    # institution side: OpenAlex name -> ROR ids (a few names belong to several OpenAlex institutions)
    aa = read(AA)
    aa = aa[(aa.institution_name != "") & aa.institution_name.isin(inst_papers.index)]
    aa = aa.assign(rid=aa.ror.map(full_id)).drop_duplicates(["institution_name", "rid"])
    inst = [{"side": "institution", "node": r.institution_name, "ror_id": r.rid,
             "ror_name": ror.get(r.rid, ("", ""))[0], "key": ror_key(r.rid, r.institution_name)} for r in aa.itertuples()]

    # company side: network node names (merge table applied) -> ROR ids
    alias = dict(read(MERGE)[["original_name", "merged_name"]].values)
    c = read(COI)
    c = c.assign(node=c[N].replace(alias))
    c = c[(c.ROR_id_matched != "") & c.node.isin(comp_papers.index)].drop_duplicates(["node", "ROR_id_matched"])
    comp = [{"side": "company", "node": r.node, "ror_id": r.ROR_id_matched, "ror_name": r.ROR_name_matched,
             "key": ror_key(r.ROR_id_matched, r.ROR_name_matched)} for r in c.itertuples()]

    k = pd.DataFrame(inst + comp)
    k = k[k.key != ""]
    # case, punctuation and accents ignored: keys equal after fold() are one key, written as
    # on the company side. Checked 2026-12-08: this joins VIR/Vir Biotechnology, Daiichi-Sankyo/Daiichi Sankyo,
    # L'Oréal/L'Oreal, Össur/Ossur, and would join MaRS (MaRS Discovery District, Toronto) with the company Mars,
    # which is therefore an exception.
    EXCEPTIONS = {"MaRS"}
    canon = {}
    for key in list(k[k.side == "company"].key) + list(k.key):
        canon.setdefault(fold(key), key)
    k["key"] = [x if x in EXCEPTIONS else canon[fold(x)] for x in k.key]
    # manual equivalences: ROR record -> company node whose key it takes
    #   Merck & Co., Inc., Rahway, NJ, USA (ROR 02891sr49, OpenAlex/ROR name of the US Merck & Co.) is the company of the
    #   node "Merck Sharp & Dohme (MSD)" (MSD = Merck & Co. outside the US; its ROR is the record MSD (Switzerland))
    #   Nutricia Research (ROR 04yx5fa32) is the same research organisation as Danone Nutricia Research (company node merged
    #   into Danone Nutricia Research in step 32, 2026-12-08)
    #   Toray (China) (ROR 041zqvj62) is the Chinese record of Toray Industries, Inc. (company node Toray merged into
    #   Toray Industries, Inc. in step 32, 2026-12-08; the country is ignored as for the other country records)
    MANUAL = {"https://ror.org/02891sr49": "Merck Sharp & Dohme (MSD)", "https://ror.org/04yx5fa32": "Danone Nutricia Research",
              "https://ror.org/041zqvj62": "Toray Industries, Inc."}
    for rid, comp in MANUAL.items():
        target = k[(k.side == "company") & (k.node == comp)].key
        assert len(target) == 1 and (k.ror_id == rid).any(), rid
        k.loc[k.ror_id == rid, "key"] = target.iloc[0]
    k["papers"] = [inst_papers.get(n, 0) if s == "institution" else comp_papers.get(n, 0) for s, n in zip(k.side, k.node)]

    # rule 4: same names on both sides (name_fold); a node without ROR gets the key of the other side, or the company name
    fi, fc = {}, {}
    for n in inst_papers.index:
        fi.setdefault(name_fold(n), []).append(n)
    for n in comp_papers.index:
        fc.setdefault(name_fold(n), []).append(n)
    keys_of = k.groupby(["side", "node"]).key.apply(set).to_dict()
    add, conflicts, same = [], [], []
    ror_company_keys = set(k[k.side == "company"].key)
    for f in sorted(set(fi) & set(fc)):
        I, C = sorted(fi[f]), sorted(fc[f])
        ik = set().union(*[keys_of.get(("institution", n), set()) for n in I])
        ck = set().union(*[keys_of.get(("company", n), set()) for n in C])
        if ik and ck and not (ik & ck):
            conflicts.append({"institution_nodes": " | ".join(I), "institution_keys": " | ".join(sorted(ik)),
                              "company_nodes": " | ".join(C), "company_keys": " | ".join(sorted(ck))})
            continue
        key = sorted(ik & ck)[0] if (ik and ck) else sorted(ck)[0] if ck else sorted(ik)[0] if ik else C[0]
        same += [(n, c) for n in I for c in C]
        for side, nodes in (("institution", I), ("company", C)):
            for n in nodes:
                # ROR wins: a company node without ROR does not join a key already held by a company node with ROR
                # (Acumen, Alzheimer's drug company, vs Acumen LLC whose ROR is the institution's; Merck SLU vs Merck KGaA)
                if side == "company" and key in ror_company_keys:
                    continue
                if (side, n) not in keys_of:
                    add.append({"side": side, "node": n, "ror_id": "", "ror_name": "", "key": key, "key_source": "same name",
                                "papers": (inst_papers if side == "institution" else comp_papers)[n]})
    pd.DataFrame(conflicts).to_csv(OUT / "same_name_conflicts.csv", index=False, encoding="utf-8-sig")
    k = pd.concat([k.assign(key_source="ROR"), pd.DataFrame(add)], ignore_index=True)
    k.sort_values(["side", "node"]).to_csv(OUT / "node_ror_keys.csv", index=False, encoding="utf-8-sig")

    # rule 5: when several company nodes share a key (one ROR record kept for an acquired
    # company: Actavis / Allergan, Quintiles / IQVIA), only the company node written as the key is the shared entity;
    # the others stay company-only nodes (acquisitions are not merged retroactively).
    kc0 = k[k.side == "company"]
    multi = kc0.groupby("key").node.nunique()
    multi = set(multi[multi > 1].index)
    # the node named as the key is kept; if there is none, the node(s) with a ROR record (e.g. key Merck: Merck KGaA is
    # kept, Merck SLU, matched to the institution "Merck, S.L.U. (Spain)" only by its name, stays apart: subsidiary)
    named = {key for key, node in zip(kc0.key, kc0.node) if key in multi and fold(node) == fold(key)}
    keep = [(key not in multi) or (fold(node) == fold(key)) or (key not in named and src == "ROR")
            for key, node, src in zip(kc0.key, kc0.node, kc0.key_source)]
    for key in multi:
        assert sum(x for x, kk in zip(keep, kc0.key) if kk == key) >= 1, f"no company node kept for {key}"
    excluded = kc0[[not x for x in keep]]
    excluded.to_csv(OUT / "company_nodes_not_shared.csv", index=False, encoding="utf-8-sig")
    print("company nodes sharing a key but kept apart:", sorted(excluded.node))
    k = pd.concat([k[k.side == "institution"], kc0[keep]], ignore_index=True)
    ki, kc = k[k.side == "institution"], k[k.side == "company"]
    keys = sorted(set(ki.key) & set(kc.key))
    rows = []
    for key in keys:
        a = ki[ki.key == key].drop_duplicates("node")
        b = kc[kc.key == key].drop_duplicates("node")
        rows.append({"shared_entity": key,
                     "institution_nodes": " | ".join(a.node), "n_institution_nodes": len(a),
                     "institution_papers": int(net[net.institution.isin(a.node)].pmcid.nunique()),
                     "company_nodes": " | ".join(b.node), "n_company_nodes": len(b),
                     "company_papers": int(net[net[N].isin(b.node)].pmcid.nunique()),
                     "ror_ids": " | ".join(sorted(set(a.ror_id) | set(b.ror_id)))})
    sh = pd.DataFrame(rows)
    sh["papers_both_sides"] = sh.institution_papers + sh.company_papers
    sh = sh.sort_values("papers_both_sides", ascending=False)
    sh.to_csv(OUT / "shared_entities.csv", index=False, encoding="utf-8-sig")

    # node pairs matched only by rule 4 (at least one side without ROR)
    only = k[k.key_source == "same name"]
    pd.DataFrame([{"node": r.node, "side": r.side, "key": r.key, "papers": r.papers} for r in only.itertuples()]
                 ).sort_values(["key", "side"]).to_csv(OUT / "same_name_only.csv", index=False, encoding="utf-8-sig")
    exact = set(inst_papers.index) & set(comp_papers.index)

    lines = [
        "# Shared entities through ROR, country ignored (2026-12-08)", "",
        f"- network nodes: institutions {len(inst_papers):,}, companies {len(comp_papers):,}",
        f"- institution nodes with a ROR id: {ki[ki.ror_id != ''].node.nunique():,}; company nodes with a ROR id: {kc[kc.ror_id != ''].node.nunique():,}",
        f"- shared entities (ROR name without country, plus same names): **{len(sh):,}**, "
        f"covering {sh.n_institution_nodes.sum():,} institution nodes and {sh.n_company_nodes.sum():,} company nodes",
        f"- entities with several institution nodes (country records): {(sh.n_institution_nodes > 1).sum():,}; "
        f"with several company nodes: {(sh.n_company_nodes > 1).sum():,}",
        f"- nodes matched only through the same name (rule 4, one side without ROR): {len(only):,} (same_name_only.csv); "
        f"same names with conflicting ROR keys, not matched: {len(conflicts):,} (same_name_conflicts.csv); "
        f"identical node names on both sides: {len(exact):,}", "",
        "## Top 30 shared entities", "",
        sh.head(30)[["shared_entity", "institution_nodes", "institution_papers", "company_nodes", "company_papers"]].to_markdown(index=False),
    ]
    (OUT / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:8]))


if __name__ == "__main__":
    main()
