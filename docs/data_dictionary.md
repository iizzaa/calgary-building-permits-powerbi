# Data dictionary

Star schema: one fact table (one row per building permit) and four dimensions.

```
             DimDate (DAX)
     Date ──┬── AppliedDate   (active)
            ├── IssuedDate    (inactive, USERELATIONSHIP)
            └── CompletedDate (inactive, USERELATIONSHIP)
                     │
DimCommunity ── FactPermits ── DimPermitType
                     │
                 DimStatus
```

## FactPermits (`data/model/fact_permits.parquet`): 222,813 rows

| Column | Type | Notes |
|---|---|---|
| PermitNum | text | Primary key, e.g. `BP2024-24370` |
| AppliedDate / IssuedDate / CompletedDate | date | Issued/Completed blank if not reached yet |
| PermitTypeKey | int | → DimPermitType |
| CommunityCode | text | → DimCommunity |
| Status | text | → DimStatus |
| Contractor | text | Upper-case; `NOT LISTED` when blank (≈ 42 % of rows) |
| HousingUnits | int | Units created by the permit (0 for most renovations) |
| EstProjectCost | currency | Applicant's estimate. Values ≤ $1 set to blank (placeholders) |
| TotalSqFt | int | Mostly only on single construction permits |
| DaysToIssue | int | IssuedDate − AppliedDate; negatives (1 row) blanked |
| DaysToComplete | int | CompletedDate − IssuedDate; negatives (24 rows) blanked |
| CostBand | text | `<$25K` … `$10M+`, `Not reported`; sort by CostBandSort |
| WeeksToIssue | text | Histogram band `0-1 wks` … `12+ wks`; sort by WeeksToIssueSort |
| Latitude / Longitude | decimal | (0, 0) placeholders (111 rows) blanked |

## DimPermitType: 989 rows
Unique combinations of the City's permit type / class / work class fields, plus:

| Column | Notes |
|---|---|
| Sector | City's `PermitClassMapped`: Residential / Non-Residential / Unspecified |
| HousingForm | Derived from `PermitClassGroup`: Single detached, Semi-detached / duplex, Townhouse / rowhouse, Apartment / condo, Secondary suite, Backyard suite, Other |
| WorkClassGroup | New / Improvement / Demolition / Unspecified |

## DimCommunity: 317 rows
From *Community District Boundaries* (surr-xmvs) + 2019 civic census population (jtpc-xgsh, the last civic census).

| Column | Notes |
|---|---|
| CitySector | Centre, North, Northeast, East, Southeast, South, West, Northwest |
| CommunityClass | Residential / Industrial / Major Park / Residual Sub Area |
| EraBuilt | City's `comm_structure`: Inner City, 1950s … 2020s, Building Out, Employment |
| GrowthStage | City's `srg`: Developing / Established / Complete / Future |
| Population2019, Dwellings2019 | Summed where a community has more than one census row. Blank for communities created after 2019 |

Communities that appear in permits but not in the boundary file (e.g. Ambleton), plus 111 permits with no community (`UNK`), are kept with sector *Unknown*. `Latitude`/`Longitude` on DimCommunity are the median location of each community's permits (used by the bubble map).

## DimStatus: 23 rows
`StatusGroup` collapses the City's 23 statuses into: In review / on hold → Under construction → Completed,
plus Cancelled / refused / expired.

## Sources
- City of Calgary, [Building Permits](https://data.calgary.ca/d/c2es-76ed) (extract taken 2026-12-02, applications 2016-01-01 → 2026-11-30)
- City of Calgary, [Community District Boundaries](https://data.calgary.ca/d/surr-xmvs)
- City of Calgary, [Historical Community Populations](https://data.calgary.ca/d/jtpc-xgsh)

Data is used under the Open Government Licence – City of Calgary (see the terms of use on data.calgary.ca).
