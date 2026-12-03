"""
Download the raw data from the City of Calgary Open Data portal (Socrata API).

  python scripts/fetch_data.py          # then: python scripts/build_model.py

Writes data/raw/calgary_building_permits_2016_2026.csv and
       data/raw/calgary_community_reference.json
Needs: pip install requests pandas
"""
import json
from pathlib import Path

import pandas as pd
import requests

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"
RAW.mkdir(parents=True, exist_ok=True)
BASE = "https://data.calgary.ca/resource"

START, END = "2016-01-01T00:00:00", "2026-12-01T00:00:00"   # applications Jan 1 2016 - Nov 30 2026
COLS = ["permitnum", "statuscurrent", "applieddate", "issueddate", "completeddate", "permittype",
        "permittypemapped", "permitclass", "permitclassgroup", "permitclassmapped", "workclass",
        "workclassgroup", "workclassmapped", "contractorname", "housingunits", "estprojectcost",
        "totalsqft", "communitycode", "communityname", "latitude", "longitude"]
# applicantname / description / addresses are deliberately left out (not needed, and may name private people)


def get(dataset, params):
    r = requests.get(f"{BASE}/{dataset}.json", params=params, timeout=120)
    r.raise_for_status()
    return r.json()


rows, offset, page = [], 0, 50_000
while True:
    batch = get("c2es-76ed", {"$select": ",".join(COLS),
                              "$where": f"applieddate >= '{START}' AND applieddate < '{END}'",
                              "$order": "permitnum", "$limit": page, "$offset": offset})
    rows += batch
    print(f"  permits: {len(rows):,}")
    if len(batch) < page:
        break
    offset += page
pd.DataFrame(rows, columns=COLS).to_csv(RAW / "calgary_building_permits_2016_2026.csv", index=False)

communities = get("surr-xmvs", {"$select": "comm_code,name,sector,class,class_code,comm_structure,srg",
                                "$limit": 5000, "$order": "comm_code"})
population = get("jtpc-xgsh", {"$where": "census_year='2019'",
                               "$select": "comm_code,name,population,occupied_dwellings",
                               "$limit": 5000, "$order": "comm_code"})
(RAW / "calgary_community_reference.json").write_text(
    json.dumps({"communities": communities, "population_2019": population}))
print(f"Done: {len(rows):,} permits, {len(communities)} communities, {len(population)} population rows")
