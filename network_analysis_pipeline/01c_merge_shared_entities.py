# Merge each shared entity into one node and recount the weights -> data/network.csv, the input of Figs. 8-10.
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
FIN = HERE / "data"
NET = FIN / "institution_company_network.csv"
AUTHORS = FIN / "institution_company_network_author_rows.csv"
SHARED = FIN / "shared_entities" / "shared_entities.csv"
N = "O-NORM_new"


def network(rows):
    g = rows.groupby(["pmcid", "institution", N], as_index=False).agg(weight=("author", "nunique"))
    s = rows.groupby(["institution", N], as_index=False).agg(n_authors_total=("author", "size"), n_pmcids_total=("pmcid", "nunique"))
    return g.merge(s, on=["institution", N])[["pmcid", "institution", N, "weight", "n_authors_total", "n_pmcids_total"]]


net = pd.read_csv(NET, dtype=str)
rows = pd.read_csv(AUTHORS, dtype=str, keep_default_na=False).drop_duplicates()
check = network(rows).astype(str)
key = ["pmcid", "institution", N]
assert check.sort_values(key).reset_index(drop=True).equals(net.sort_values(key).reset_index(drop=True)), "recount differs"

sh = pd.read_csv(SHARED, dtype=str, keep_default_na=False)
ren = {i: r.company_nodes for r in sh.itertuples() for i in r.institution_nodes.split(" | ") if i != r.company_nodes}
new = network(rows.assign(institution=rows.institution.replace(ren)).drop_duplicates())
new.to_csv(FIN / "network.csv", index=False, encoding="utf-8-sig")
both = set(new.institution) & set(new[N])
print(f"institution nodes renamed {len(ren):,}; rows {len(net):,} -> {len(new):,}; institutions {net.institution.nunique():,} -> "
      f"{new.institution.nunique():,}; names on both sides {len(set(net.institution) & set(net[N])):,} -> {len(both):,} "
      f"(shared entities {len(sh):,})")
