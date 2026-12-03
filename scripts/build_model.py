"""
Build the star-schema model used by the Power BI report.

Input  (data/raw/):
  calgary_building_permits_2016_2026.csv   - City of Calgary "Building Permits" (c2es-76ed)
  calgary_community_reference.json         - "Community District Boundaries" (surr-xmvs)
                                             + "Historical Community Populations" 2019 (jtpc-xgsh)
Output (data/model/):
  fact_permits.parquet, dim_community.csv, dim_permit_type.csv, dim_status.csv
  docs/expected_values.md  - reference numbers to check the Power BI visuals against

Run:  python scripts/build_model.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "model"
DOCS = ROOT / "docs"
OUT.mkdir(parents=True, exist_ok=True)

# --------------------------------------------------------------------------- load
df = pd.read_csv(
    RAW / "calgary_building_permits_2016_2026.csv",
    low_memory=False,
    parse_dates=["applieddate", "issueddate", "completeddate"],
)
ref = json.loads((RAW / "calgary_community_reference.json").read_text())
raw_rows = len(df)

# --------------------------------------------------------------------------- clean
df = df.drop_duplicates("permitnum")
for c in ["applieddate", "issueddate", "completeddate"]:
    df[c] = df[c].dt.normalize()

# (0, 0) coordinates are missing values, not a point in the Atlantic
bad_geo = (df.latitude == 0) | (df.longitude == 0)
df.loc[bad_geo, ["latitude", "longitude"]] = np.nan

# $0.01 / $1 costs are placeholders entered to get past a required field
df.loc[df.estprojectcost <= 1, "estprojectcost"] = np.nan
df.loc[df.totalsqft <= 0, "totalsqft"] = np.nan

df["days_to_issue"] = (df.issueddate - df.applieddate).dt.days
df["days_to_complete"] = (df.completeddate - df.issueddate).dt.days
df.loc[df.days_to_issue < 0, "days_to_issue"] = np.nan
df.loc[df.days_to_complete < 0, "days_to_complete"] = np.nan

wk = (df.days_to_issue // 7).clip(upper=12)
df["issue_week_sort"] = wk
df["issue_week_band"] = wk.map(lambda w: "12+ wks" if w == 12 else f"{int(w)}-{int(w)+1} wks" if pd.notna(w) else None)
df["communitycode"] = df.communitycode.fillna("UNK")
df["communityname"] = df.communityname.fillna("Unknown")
df["contractorname"] = df.contractorname.fillna("Not listed").str.strip().str.upper()

bins = [0, 25_000, 100_000, 500_000, 1_000_000, 10_000_000, np.inf]
labels = ["1 <$25K", "2 $25K-100K", "3 $100K-500K", "4 $500K-1M", "5 $1M-10M", "6 $10M+"]
df["cost_band"] = pd.cut(df.estprojectcost, bins=bins, labels=labels, right=False).astype(str)
df.loc[df.estprojectcost.isna(), "cost_band"] = "0 Not reported"

# --------------------------------------------------------------------------- dim_status
status_group = {
    "Completed": "Completed",
    "File Closed": "Completed",
    "Final Phase": "Under construction",
    "Issued Permit": "Under construction",
    "Pre Backfill Phase": "Under construction",
    "Pre Board Phase": "Under construction",
    "Work Restarted": "Under construction",
    "Re-instated": "Under construction",
    "Cancelled": "Cancelled / refused / expired",
    "Refused": "Cancelled / refused / expired",
    "Expired": "Cancelled / refused / expired",
    "Suspended-Expired": "Cancelled / refused / expired",
}
dim_status = pd.DataFrame({"Status": sorted(df.statuscurrent.unique())})
dim_status["StatusGroup"] = dim_status.Status.map(status_group).fillna("In review / on hold")
order = {"In review / on hold": 1, "Under construction": 2, "Completed": 3, "Cancelled / refused / expired": 4}
dim_status["StatusGroupSort"] = dim_status.StatusGroup.map(order)

# --------------------------------------------------------------------------- dim_permit_type
pt_cols = ["permittype", "permittypemapped", "permitclass", "permitclassgroup",
           "permitclassmapped", "workclass", "workclassgroup", "workclassmapped"]
df["workclassmapped"] = df.workclassmapped.fillna("Unspecified")
dim_pt = df[pt_cols].drop_duplicates().sort_values(pt_cols).reset_index(drop=True)
dim_pt.insert(0, "PermitTypeKey", dim_pt.index + 1)
housing = {"Single Family": "Single detached", "Two Family": "Semi-detached / duplex",
           "Townhouse": "Townhouse / rowhouse", "Apartment": "Apartment / condo",
           "Secondary Suites": "Secondary suite", "Additional Dwelling": "Backyard suite"}
dim_pt["HousingForm"] = dim_pt.permitclassgroup.map(housing).fillna("Other")
df = df.merge(dim_pt, on=pt_cols, how="left")
dim_pt = dim_pt.rename(columns={
    "permittype": "PermitType", "permittypemapped": "PermitTypeMapped",
    "permitclass": "PermitClass", "permitclassgroup": "PermitClassGroup",
    "permitclassmapped": "Sector", "workclass": "WorkClass",
    "workclassgroup": "WorkClassGroup", "workclassmapped": "WorkClassMapped"})

# --------------------------------------------------------------------------- dim_community
com = pd.DataFrame(ref["communities"]).rename(columns={
    "comm_code": "CommunityCode", "name": "CommunityName", "sector": "CitySector",
    "class": "CommunityClass", "comm_structure": "EraBuilt", "srg": "GrowthStage"})
com = com.drop(columns=["class_code"])
pop = (pd.DataFrame(ref["population_2019"])
       .assign(population=lambda x: pd.to_numeric(x.population),
               occupied_dwellings=lambda x: pd.to_numeric(x.occupied_dwellings))
       .groupby("comm_code", as_index=False)[["population", "occupied_dwellings"]].sum()
       .rename(columns={"comm_code": "CommunityCode", "population": "Population2019",
                        "occupied_dwellings": "Dwellings2019"}))
com = com.merge(pop, on="CommunityCode", how="left")
# communities that appear in permits but not in the boundary file (e.g. new ones like Ambleton)
missing = (df.loc[~df.communitycode.isin(com.CommunityCode), ["communitycode", "communityname"]]
           .drop_duplicates("communitycode")
           .rename(columns={"communitycode": "CommunityCode", "communityname": "CommunityName"}))
com = pd.concat([com, missing], ignore_index=True)
for c in ["CitySector", "CommunityClass", "EraBuilt", "GrowthStage"]:
    com[c] = com[c].replace({"": np.nan, "N/A": np.nan}).fillna("Unknown").str.title()
com["EraBuilt"] = com.EraBuilt.str.replace(r"(\d)S\b", r"\1s", regex=True)
com["CommunityName"] = com.CommunityName.str.title()
cent = (df.dropna(subset=["latitude"]).groupby("communitycode")[["latitude", "longitude"]].median()
        .round(5).rename(columns={"latitude": "Latitude", "longitude": "Longitude"}))
com = com.merge(cent, left_on="CommunityCode", right_index=True, how="left")
com["MapLocation"] = com.CommunityName + ", Calgary, Alberta, Canada"
com = com.sort_values("CommunityCode").reset_index(drop=True)

# --------------------------------------------------------------------------- fact
fact = df.rename(columns={
    "permitnum": "PermitNum", "statuscurrent": "Status", "applieddate": "AppliedDate",
    "issueddate": "IssuedDate", "completeddate": "CompletedDate",
    "communitycode": "CommunityCode", "contractorname": "Contractor",
    "housingunits": "HousingUnits", "estprojectcost": "EstProjectCost",
    "totalsqft": "TotalSqFt", "latitude": "Latitude", "longitude": "Longitude",
    "days_to_issue": "DaysToIssue", "days_to_complete": "DaysToComplete",
    "cost_band": "CostBand", "issue_week_band": "WeeksToIssue", "issue_week_sort": "WeeksToIssueSort"})[[
    "PermitNum", "AppliedDate", "IssuedDate", "CompletedDate", "PermitTypeKey", "CommunityCode",
    "Status", "Contractor", "HousingUnits", "EstProjectCost", "TotalSqFt",
    "DaysToIssue", "DaysToComplete", "WeeksToIssue", "WeeksToIssueSort", "CostBand",
    "Latitude", "Longitude"]]
fact["HousingUnits"] = fact.HousingUnits.fillna(0).astype(int)
for c in ["DaysToIssue", "DaysToComplete", "TotalSqFt", "WeeksToIssueSort"]:
    fact[c] = fact[c].round().astype("Int64")
fact["Latitude"] = fact.Latitude.round(5)
fact["Longitude"] = fact.Longitude.round(5)
fact["EstProjectCost"] = fact.EstProjectCost.round(2)

# Parquet keeps the 220K-row fact table small (~5 MB vs ~29 MB as CSV); Power BI reads it natively
(OUT / "fact_permits.csv").unlink(missing_ok=True)
fact_pq = fact.copy()
for c in ["AppliedDate", "IssuedDate", "CompletedDate"]:
    fact_pq[c] = fact_pq[c].dt.date
fact_pq.to_parquet(OUT / "fact_permits.parquet", index=False, engine="pyarrow")
dim_pt.to_csv(OUT / "dim_permit_type.csv", index=False)
com.to_csv(OUT / "dim_community.csv", index=False)
dim_status.to_csv(OUT / "dim_status.csv", index=False)

# --------------------------------------------------------------------------- expected values
f = fact.merge(dim_pt, on="PermitTypeKey").merge(com, on="CommunityCode", how="left") \
        .merge(dim_status, on="Status")
f["Year"] = f.AppliedDate.dt.year
cutoff = f.AppliedDate.max()
issued = f[f.IssuedDate.notna()].copy()   # permits that were issued, dated by application


def money(x):
    return f"${x/1e9:,.2f}B" if x >= 1e9 else f"${x/1e6:,.1f}M"


def md(frame):
    cols = list(frame.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in frame.itertuples(index=False):
        lines.append("| " + " | ".join(str(v) for v in r) + " |")
    return "\n".join(lines)


nu = f[(f.HousingUnits > 0) & f.EstProjectCost.notna() & (f.WorkClassGroup == "New")]
vpu = nu.EstProjectCost.sum() / nu.HousingUnits.sum()

ytd_mask = lambda d: (d.dt.month < cutoff.month) | ((d.dt.month == cutoff.month) & (d.dt.day <= cutoff.day))
cy = f[(f.Year == cutoff.year)]
py = f[(f.Year == cutoff.year - 1) & ytd_mask(f.AppliedDate)]

ytd = f[ytd_mask(f.AppliedDate)].groupby("Year").agg(P=("PermitNum", "size"), U=("HousingUnits", "sum"),
                                                     V=("EstProjectCost", "sum"))
yoy = pd.DataFrame({"Year": ytd.index[1:],
                    "Permits YTD": [f"{v:,}" for v in ytd.P.values[1:]],
                    "Permits YoY %": [f"{v:+.1%}" for v in (ytd.P / ytd.P.shift() - 1).values[1:]],
                    "Units YoY %": [f"{v:+.1%}" for v in (ytd.U / ytd.U.shift() - 1).values[1:]],
                    "Value YoY %": [f"{v:+.1%}" for v in (ytd.V / ytd.V.shift() - 1).values[1:]]})
by_year = f.groupby("Year").agg(Permits=("PermitNum", "size"),
                                EstValue=("EstProjectCost", "sum"),
                                MedianDaysToIssue=("DaysToIssue", "median")).reset_index()
by_year["EstValue"] = by_year.EstValue.map(money)
units_issued = (issued.pivot_table(index="Year", columns="HousingForm", values="HousingUnits",
                                    aggfunc="sum", fill_value=0)
                .drop(columns=["Other"], errors="ignore").reset_index())
units_issued["Total (incl. Other)"] = issued.groupby("Year").HousingUnits.sum().values
sector_units = issued.groupby("CitySector").HousingUnits.sum().sort_values(ascending=False).reset_index()
top_comm = (f.groupby("CommunityName").agg(Permits=("PermitNum", "size"),
                                          Units=("HousingUnits", "sum"))
            .sort_values("Permits", ascending=False).head(10).reset_index())
proc = (f[f.DaysToIssue.notna()].groupby("PermitType").DaysToIssue
        .agg(Median="median", P90=lambda s: s.quantile(0.9), Permits="size").reset_index()
        .sort_values("Permits", ascending=False))
status = f.groupby("StatusGroup").size().reset_index(name="Permits")
contr = (f[f.Contractor != "NOT LISTED"].groupby("Contractor")
         .agg(Permits=("PermitNum", "size"), EstValue=("EstProjectCost", "sum"))
         .sort_values("EstValue", ascending=False).head(10).reset_index())
contr["EstValue"] = contr.EstValue.map(money)
bands = f.groupby("CostBand").agg(Permits=("PermitNum", "size"), EstValue=("EstProjectCost", "sum")).reset_index()
bands["EstValue"] = bands.EstValue.map(money)

doc = f"""# Expected values

Generated by `scripts/build_model.py`. Use these to check that your Power BI visuals are right.
If a card or visual shows a different number, the filter context or a relationship is probably off.

Data covers permits **applied** from {f.AppliedDate.min():%Y-%m-%d} to {cutoff:%Y-%m-%d}
({len(f):,} permits; {raw_rows - len(f):,} duplicates removed). {cutoff.year} is a partial year.

## Headline KPIs (all years, no filters)

| Measure | Value |
|---|---|
| Permits | {len(f):,} |
| Est. Construction Value | {money(f.EstProjectCost.sum())} |
| Housing Units (applied) | {int(f.HousingUnits.sum()):,} |
| Housing Units (issued) | {int(issued.HousingUnits.sum()):,} |
| Median Days to Issue | {f.DaysToIssue.median():.0f} |
| P90 Days to Issue | {f.DaysToIssue.quantile(0.9):.0f} |
| Open permits (in review / on hold) | {int((f.StatusGroup == 'In review / on hold').sum()):,} |
| % Issued Within 30 Days | {(f.DaysToIssue <= 30).sum() / f.DaysToIssue.notna().sum():.1%} |
| Cancellation Rate | {(f.StatusGroup == 'Cancelled / refused / expired').mean():.1%} |
| Median Project Value | ${f.EstProjectCost.median():,.0f} |
| Large Projects ($10M+) | {int((f.EstProjectCost >= 1e7).sum()):,} |
| Large Project Value Share % | {f.loc[f.EstProjectCost >= 1e7, 'EstProjectCost'].sum() / f.EstProjectCost.sum():.1%} |
| Value per New Housing Unit | ${vpu:,.0f} |

## {cutoff.year} YTD vs same period {cutoff.year - 1} (Jan 1 - {cutoff:%b %d})

| Measure | {cutoff.year} YTD | {cutoff.year - 1} same period | YoY |
|---|---|---|---|
| Permits | {len(cy):,} | {len(py):,} | {len(cy)/len(py)-1:+.1%} |
| Housing Units (applied) | {int(cy.HousingUnits.sum()):,} | {int(py.HousingUnits.sum()):,} | {cy.HousingUnits.sum()/py.HousingUnits.sum()-1:+.1%} |
| Est. Construction Value | {money(cy.EstProjectCost.sum())} | {money(py.EstProjectCost.sum())} | {cy.EstProjectCost.sum()/py.EstProjectCost.sum()-1:+.1%} |

## YoY cards for each selected year (Jan 1 - {cutoff:%b %d} vs same days the year before)

{md(yoy)}

## By application year

{md(by_year)}

## Housing units on issued permits, by application year and housing form

{md(units_issued)}

## Housing units on issued permits, by city sector (all years)

{md(sector_units)}

## Top 10 communities by permits

{md(top_comm)}

## Days to issue, by permit type

{md(proc.round(0))}

## Permits by status group

{md(status)}

## Top 10 contractors by est. value (excludes "Not listed")

{md(contr)}

## Cost bands

{md(bands)}
"""
(DOCS).mkdir(exist_ok=True)
(DOCS / "expected_values.md").write_text(doc)

print(f"fact_permits: {len(fact):,} rows | dim_permit_type: {len(dim_pt)} | "
      f"dim_community: {len(com)} | dim_status: {len(dim_status)}")
print(f"Coordinates blanked: {int(bad_geo.sum())} | cutoff: {cutoff:%Y-%m-%d}")
