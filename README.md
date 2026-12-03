# Calgary Building Permits: Power BI Report

**A 5-page Power BI report on ten years of City of Calgary building permits (2016–2026):
222,813 permits, $63.6B in estimated construction and 168K housing units.**

![Overview](screenshots/01-overview.png)

**Tools:** Power BI Desktop · DAX · Power Query (M) · star-schema modelling · Power BI Project (PBIP / TMDL / PBIR) · Python (pandas, pyarrow)

📄 **[Full report as PDF](powerbi/Calgary_Building_Permits.pdf)** · 📊 **Open it yourself:** `powerbi/CalgaryPermits.pbip`

---

## Business questions

1. Is permit activity in Calgary growing, and how does this year compare with the same period last year?
2. What kind of housing is being permitted, and where?
3. How long does it take the City to issue a permit, and is that changing?
4. Where is the construction money going, and who is building it?

## Key findings

| | Finding |
|---|---|
| 📈 | **Housing units on issued permits grew 2.5×**, from 10,349 (2016 applications) to 25,703 (2024), the peak year. |
| 🏢 | **Apartments are now the largest housing form**: 10,181 units in 2024, nearly double single-detached (5,458). |
| 🏠 | **Secondary suites took off**: about 200 a year in 2016–2018, then 2,851 in 2020 and 3,318 in 2024. |
| 🗺️ | **54% of new units are in developing communities** on the city's edge (Cornerstone, Mahogany, Livingston and Seton lead). Among established areas, Downtown, Bridgeland/Riverside and Haysboro added the most units per resident. |
| ⏱️ | **Median time to issue a permit rose from ~7 days (2016–2019) to 15–24 days (2021–2026).** Commercial / multi-family permits take a median of 27 days, with P90 = 108. |
| 💰 | **0.4% of permits ($10M+ projects) carry 37.5% of all estimated construction value.** |
| 📅 | **2026 YTD (Jan 1–Nov 30) vs the same period in 2025:** permits −1.4%, housing units −9.9%, construction value +8.4%. |

## Report pages

| Housing Supply | Where Calgary Is Growing |
|---|---|
| ![Housing](screenshots/02-housing-supply.png) | ![Map](screenshots/03-growth-map.png) |
| **Permit Processing** | **Investment & Contractors** |
| ![Processing](screenshots/04-permit-processing.png) | ![Investment](screenshots/05-investment-contractors.png) |

| Page | What it shows |
|---|---|
| **1 · Overview** | KPI cards, like-for-like YoY, monthly applications with 12-month average, work-type mix, top 10 communities |
| **2 · Housing Supply** | Units by housing form (absolute and mix %), city sector × growth stage, suites trend |
| **3 · Where Calgary Is Growing** | Bubble map of new units by community (plotted from permit coordinates), sector treemap, infill hot-spot table with per-capita rates |
| **4 · Permit Processing** | Median and P90 days to issue, applications vs issued (role-playing date), days by permit type, weeks-to-issue histogram |
| **5 · Investment & Contractors** | Value by project size, decomposition tree, top 15 contractors, volume-vs-value scatter |

All pages have Year and category slicers, and every visual cross-filters.

## Data model

```mermaid
erDiagram
    FactPermits }o--|| DimDate : "AppliedDate (active)"
    FactPermits }o..|| DimDate : "IssuedDate (inactive)"
    FactPermits }o..|| DimDate : "CompletedDate (inactive)"
    FactPermits }o--|| DimCommunity : CommunityCode
    FactPermits }o--|| DimPermitType : PermitTypeKey
    FactPermits }o--|| DimStatus : Status
    FactPermits {
        string PermitNum
        date AppliedDate
        date IssuedDate
        int HousingUnits
        currency EstProjectCost
        int DaysToIssue
        string Contractor
    }
    DimCommunity {
        string CommunityCode PK
        string CitySector
        string GrowthStage
        int Population2019
    }
    DimPermitType {
        int PermitTypeKey PK
        string Sector
        string HousingForm
        string WorkClassGroup
    }
    DimDate {
        date Date PK
        int Year
        bool IsYTDComparable
    }
```

A star schema with one fact table (one row per permit) and four dimensions. `DimDate` is a **role-playing
dimension**: the active relationship is on `AppliedDate`, with inactive relationships on `IssuedDate` and
`CompletedDate`. Measures switch between them with `USERELATIONSHIP`. See the [data dictionary](docs/data_dictionary.md).

## DAX highlights

All 42 measures (in display folders) are in
[`FactPermits.tmdl`](powerbi/CalgaryPermits.SemanticModel/definition/tables/FactPermits.tmdl).

**Like-for-like YoY for a partial year.** The data ends Nov 30, so comparing calendar years would put
11 months against 12. A calculated column on the date table flags Jan 1 → cut-off day in *every* year, and the
cards default to the latest year when no year is selected:

```dax
Selected Year = IF ( HASONEVALUE ( DimDate[Year] ), VALUES ( DimDate[Year] ), YEAR ( [Data As Of] ) )

Permits YTD PY =
VAR y = [Selected Year]
RETURN CALCULATE ( [Permits], DimDate[IsYTDComparable] = TRUE (), DimDate[Year] = y - 1 )

Permits YoY % = DIVIDE ( [Permits YTD] - [Permits YTD PY], [Permits YTD PY] )
```

**Role-playing date** (applications vs permits issued on the same timeline):

```dax
Permits Issued (by issue date) =
CALCULATE ( [Permits], USERELATIONSHIP ( FactPermits[IssuedDate], DimDate[Date] ) )
```

**Row-level filter inside an iterator** (cost per new unit, only where both cost and units exist):

```dax
Value per New Housing Unit =
VAR NewHousing =
    FILTER ( FactPermits,
        FactPermits[HousingUnits] > 0
            && NOT ISBLANK ( FactPermits[EstProjectCost] )
            && RELATED ( DimPermitType[WorkClassGroup] ) = "New" )
RETURN DIVIDE ( SUMX ( NewHousing, FactPermits[EstProjectCost] ), SUMX ( NewHousing, FactPermits[HousingUnits] ) )
```

Also: median and P90 (`PERCENTILE.INC`); `RANKX` over `ALLSELECTED` with `ISINSCOPE`, used for Top-N visual filters;
a rolling 12-month average with `DATESINPERIOD`; dynamic titles driven by measures.

## Report as code

The report is saved as a **Power BI Project (PBIP)**: the semantic model is in TMDL and the report pages are in PBIR JSON,
so every measure, relationship and visual is reviewable in a git diff. `scripts/build_pbip.py` generates the
whole project (model, 5 pages, 46 visuals) from Python, and the output was opened, refreshed and checked in
Power BI Desktop.

## Validation

Every headline number was calculated a second time in Python (`scripts/build_model.py` → [`docs/expected_values.md`](docs/expected_values.md))
and checked against the Power BI visuals. Examples: 222,813 permits, median 14 days to issue, P90 62, 75.7% issued within 30 days,
825 projects of $10M+, and 2026 YoY of −1.4%.

## Data preparation

| Step | Where | Why |
|---|---|---|
| Pull 2016–2026 permits from the Socrata API, dropping applicant names and descriptions | `scripts/fetch_data.py` | Only the columns needed, and no personal data |
| Blank `(0,0)` coordinates (111 rows), costs ≤ $1 (486 placeholders), negative durations | `scripts/build_model.py` | Placeholder values distort maps, sums and medians |
| Build `DimPermitType` (989 combos) with a derived `HousingForm` | `build_model.py` | Readable housing categories |
| Join community boundaries + 2019 census population; community centroids | `build_model.py` | Sector, growth stage, per-capita rates, bubble map |
| Collapse 23 statuses into 4 status groups | `build_model.py` | Readable pipeline view |
| Save the fact table as Parquet (6 MB vs 29 MB CSV) | `build_model.py` | Small repo, fast refresh |
| Type columns and add sort keys through a `DataFolder` parameter | Power Query, in the TMDL partitions | Refreshable, portable source |

## Run it

1. Install [Power BI Desktop](https://aka.ms/pbidesktopstore) (free).
2. Clone this repo, then open `powerbi/CalgaryPermits.pbip`.
3. **Transform data › Edit parameters** → set `DataFolder` to your clone's `data\model\` folder (keep the trailing `\`) → **Refresh**.

To rebuild from source:

```bash
pip install -r requirements.txt
python scripts/fetch_data.py                                   # ~65 MB from data.calgary.ca
python scripts/build_model.py                                  # data/model/* + docs/expected_values.md
python scripts/build_pbip.py --data-folder "C:\path\to\repo\data\model\\"
```

## Repo structure

```
├── data/
│   ├── raw/                     community reference JSON (permits CSV is git-ignored; run fetch_data.py)
│   └── model/                   fact_permits.parquet + dimension CSVs loaded by Power BI
├── docs/                        data dictionary, expected values
├── powerbi/
│   ├── CalgaryPermits.pbip      ← open this in Power BI Desktop
│   ├── CalgaryPermits.SemanticModel/   TMDL: tables, Power Query, relationships, measures
│   ├── CalgaryPermits.Report/          PBIR: pages and visuals
│   ├── Calgary_Building_Permits.pdf    exported report
│   └── theme/                   colour-blind-safe report theme
├── screenshots/
└── scripts/                     fetch_data.py, build_model.py, build_pbip.py
```

## Limitations

- `EstProjectCost` is the applicant's estimate, not the final cost; 11% of permits report none.
- Population is from the 2019 civic census (the last one), so per-capita rates are shown only for established communities with ≥ 5,000 residents.
- Applications that aren't issued yet are excluded from days-to-issue, so the 2026 median may still move.
- Permits *issued* in early 2016 that were applied for in 2015 are outside the extract.
- The map is a coordinate bubble plot with no basemap, so it renders without a Power BI sign-in. Azure Maps can replace it when signed in.

## Data source & licence

City of Calgary Open Data: [Building Permits](https://data.calgary.ca/d/c2es-76ed),
[Community District Boundaries](https://data.calgary.ca/d/surr-xmvs),
[Historical Community Populations](https://data.calgary.ca/d/jtpc-xgsh). Extract taken 2026-12-02, under the
Open Government Licence – City of Calgary. Code and report: MIT.
