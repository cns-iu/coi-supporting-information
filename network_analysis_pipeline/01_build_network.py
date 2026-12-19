# Build the AA-institution - COI-company network from the final dataset (inputs and outputs: see README.md).
import re
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
INP = DATA / "build_inputs"

MAP_FILE = INP / "author_matches.csv"
COI_FILE = INP / "final_dataset.csv"
TODAY = INP / "openalex_affiliations.csv"
CMP = INP / "openalex_affiliation_comparison.csv"
COMPANY_MERGE = INP / "company_name_merges.csv"           # duplicate spellings on the company side
# COI authors not in the January match table whose name is at one position of today's OpenAlex author list
# (2026-11-23: rows with added = yes are used, checked on the name)
SUPPLEMENT_1 = INP / "author_matches_added_1.csv"
# 2026-12-07: authors corrected in step 29 of the data corrections, found by name in the 11-22 author list
SUPPLEMENT_2 = INP / "author_matches_added_2.csv"
OUT = DATA / "institution_company_network"
N = "O-NORM_new"


def norm_str(s):
    return "" if pd.isna(s) else re.sub(r"\s+", " ", str(s).strip().lower())


def affiliations(keys, sup):
    """Author-institution rows (pk, ak, institution_name) for the (pk, ak) in keys.
    sup: (pk, ak) -> (pmcid, OpenAlex author position) of the supplementary authors; they take the OpenAlex
    institutions of that position (or, without one, its affiliation texts)."""
    c = pd.read_csv(CMP, dtype=str, keep_default_na=False)
    c["pk"], c["ak"] = c.pmcid.str.strip().str.lower(), c.author_january.map(norm_str)
    c = c[[k in keys and k not in sup for k in zip(c.pk, c.ak)]].drop_duplicates(["pk", "ak"])
    new = pd.read_csv(TODAY, dtype=str, keep_default_na=False)
    named = new[new.institution_name != ""]                          # OpenAlex institution names, as given
    today = named.groupby(["pmcid", "author_name"]).institution_name.apply(lambda s: list(dict.fromkeys(s))).to_dict()
    texts = new.groupby(["pmcid", "author_name"]).all_affiliation_text.first().to_dict()
    today_pos = named.groupby(["pmcid", "author_position"]).institution_name.apply(lambda s: list(dict.fromkeys(s))).to_dict()
    texts_pos = new.groupby(["pmcid", "author_position"]).all_affiliation_text.first().to_dict()
    rows = []

    def add(k, names):
        rows.extend({"pk": k[0], "ak": k[1], "institution_name": n} for n in names)

    def by_text(k, text):
        """No OpenAlex institution: each affiliation text of OpenAlex is one institution, exactly as written."""
        add(k, dict.fromkeys(t.strip() for t in text.split(" || ") if t.strip()))

    for r in c.itertuples():
        k, cat, now = (r.pk, r.ak), r.category, (r.pmcid, r.author_new)
        if cat in ("same", "changed", "added_in_new"):
            add(k, today.get(now, []))
        elif cat in ("empty_in_new", "empty_in_both"):
            by_text(k, texts.get(now, ""))
        # author_not_in_new: the author is not in the 2026-11-22 OpenAlex record -> no institution, the author drops out
    for k, now in sup.items():
        if k not in keys:
            continue
        if now in today_pos:
            add(k, today_pos[now])
        else:
            by_text(k, texts_pos.get(now, ""))
    return pd.DataFrame(rows)


def author_rows():
    """One row per (paper, COI author, company, institution)."""
    m = pd.read_csv(MAP_FILE, dtype=str)
    m = m[m.matched_author_name.notna() & (m.matched_author_name.str.strip() != "")].copy()
    s = pd.concat([pd.read_csv(f, dtype=str, keep_default_na=False) for f in (SUPPLEMENT_1, SUPPLEMENT_2)], ignore_index=True)
    s = s[s.added == "yes"]
    m = pd.concat([m, s[["pmcid", "pubmed_name", "matched_author_name"]]], ignore_index=True)
    m["pk"], m["uk"], m["ak"] = m.pmcid.str.strip().str.lower(), m.pubmed_name.map(norm_str), m.matched_author_name.map(norm_str)
    sup = {(p.strip().lower(), norm_str(a)): (p.strip(), pos) for p, a, pos in zip(s.pmcid, s.matched_author_name, s.author_position)}
    c = pd.read_csv(COI_FILE, dtype=str)
    c["pk"], c["uk"] = c.pmcid.str.strip().str.lower(), c.pubmed_name.map(norm_str)
    x = m[["pmcid", "matched_author_name", "pk", "uk", "ak"]].merge(c[["pk", "uk", N]].drop_duplicates(), on=["pk", "uk"])
    a = affiliations(set(zip(x.pk, x.ak)), sup)
    x = x.merge(a.drop_duplicates(), on=["pk", "ak"])
    x["institution"] = x.institution_name.where(x.institution_name.str.strip() != "", "")   # OpenAlex names and texts as given
    x["author"] = x.matched_author_name.str.strip()
    x = x[(x.institution != "") & x[N].notna() & (x[N].str.strip() != "")]
    return x[["pmcid", "author", "institution", N]]


def network(rows):
    g = rows.groupby(["pmcid", "institution", N], as_index=False).agg(weight=("author", "nunique"))
    s = rows.groupby(["institution", N], as_index=False).agg(n_authors_total=("author", "size"), n_pmcids_total=("pmcid", "nunique"))
    return g.merge(s, on=["institution", N])[["pmcid", "institution", N, "weight", "n_authors_total", "n_pmcids_total"]]


def main():
    rows = author_rows()
    # company side: merge duplicate spellings of one company (company_name_merges.csv); institution names are not touched
    alias = dict(pd.read_csv(COMPANY_MERGE, dtype=str, keep_default_na=False)[["original_name", "merged_name"]].values)
    n_alias = int(rows[N].isin(alias).sum())
    rows[N] = rows[N].replace(alias)                          # company side only; institutions are OpenAlex as given
    print(f"company merge table: {len(alias)} spellings, {n_alias} author-company rows renamed")
    after = rows.drop_duplicates()
    after.to_csv(f"{OUT}_author_rows.csv", index=False, encoding="utf-8-sig")
    net = network(after)
    net.to_csv(f"{OUT}.csv", index=False, encoding="utf-8-sig")
    print(f"papers {after.pmcid.nunique()}, institution nodes {after.institution.nunique()}, company nodes {after[N].nunique()}, "
          f"institution-company edges {len(after.drop_duplicates(['institution', N]))}, paper-level edges {len(net)}, "
          f"author-papers {len(after.drop_duplicates(['pmcid', 'author']))}")
    print(f"edges (paper level) written: {len(net)} -> {OUT.name}.csv")


if __name__ == "__main__":
    main()
