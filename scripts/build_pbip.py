"""
Generate the Power BI Project (PBIP) for the Calgary building permits report:
  powerbi/CalgaryPermits.pbip
  powerbi/CalgaryPermits.SemanticModel/   (TMDL: tables, Power Query, relationships, DAX measures)
  powerbi/CalgaryPermits.Report/          (PBIR: 5 pages of visuals)

  python scripts/build_pbip.py --data-folder "C:\\path\\to\\repo\\data\\model\\"

Open powerbi/CalgaryPermits.pbip in Power BI Desktop and click Refresh.
"""
import argparse
import json
import shutil
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PBI = ROOT / "powerbi"
NAME = "CalgaryPermits"
SM = PBI / f"{NAME}.SemanticModel"
RP = PBI / f"{NAME}.Report"
SCHEMA = "https://developer.microsoft.com/json-schemas/fabric"

ap = argparse.ArgumentParser()
ap.add_argument("--data-folder", default=r"C:\Projects\calgary-building-permits-powerbi\data\model" + "\\")
args = ap.parse_args()
DATA_FOLDER = args.data_folder if args.data_folder.endswith("\\") else args.data_folder + "\\"


def write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def wjson(path: Path, obj):
    write(path, json.dumps(obj, indent=2, ensure_ascii=False))


def stable_id(*parts):
    return uuid.uuid5(uuid.NAMESPACE_URL, "calgary-permits/" + "/".join(parts))


for d in (SM, RP):
    if d.exists():
        shutil.rmtree(d)

# =============================================================================
# SEMANTIC MODEL (TMDL)
# =============================================================================
T = "\t"


def q(name):  # TMDL object name quoting
    return name if name.replace("_", "").isalnum() else "'" + name.replace("'", "''") + "'"


def column(name, dtype, fmt=None, hidden=False, sort_by=None, category=None, summarize="none",
           key=False, expr=None):
    head = f"{T}column {q(name)}" + (f" = {expr}" if expr else "")
    lines = [head, f"{T*2}dataType: {dtype}"]
    if hidden:
        lines.append(f"{T*2}isHidden")
    if key:
        lines.append(f"{T*2}isKey")
    if fmt:
        lines.append(f"{T*2}formatString: {fmt}")
    if category:
        lines.append(f"{T*2}dataCategory: {category}")
    lines.append(f"{T*2}summarizeBy: {summarize}")
    if not expr:
        lines.append(f"{T*2}sourceColumn: {name}")
    if sort_by:
        lines.append(f"{T*2}sortByColumn: {q(sort_by)}")
    return "\n".join(lines) + "\n"


def measure(name, dax, fmt=None, folder=None, desc=None):
    dax = dax.strip("\n")
    if "\n" in dax:
        body = "\n".join(T * 3 + ln for ln in dax.splitlines())
        head = f"{T}measure {q(name)} =\n{body}"
    else:
        head = f"{T}measure {q(name)} = {dax}"
    out = (f"{T}/// {desc}\n" if desc else "") + head + "\n"
    if fmt:
        out += f"{T*2}formatString: {fmt}\n"
    if folder:
        out += f"{T*2}displayFolder: {folder}\n"
    return out


def m_partition(table, m):
    body = "\n".join(T * 4 + ln for ln in m.strip("\n").splitlines())
    return f"{T}partition {q(table)} = m\n{T*2}mode: import\n{T*2}source =\n{body}\n"


def table(name, cols, partition, measures="", data_category=None):
    out = f"table {q(name)}\n"
    if data_category:
        out += f"{T}dataCategory: {data_category}\n"
    out += "\n"
    if measures:
        out += measures + "\n"
    out += "\n".join(cols) + "\n" + partition
    return out


def csv_m(file, types):
    t = ", ".join(f'{{"{c}", {ty}}}' for c, ty in types)
    return f'''let
    Source = Csv.Document(File.Contents(DataFolder & "{file}"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed = Table.TransformColumnTypes(Headers, {{{t}}}, "en-US")
in
    Typed'''


# ---------- measures ---------------------------------------------------------
F_CORE, F_TIME, F_PROC, F_GEO, F_INV = "1 Core", "2 Time", "3 Processing", "4 Geography", "5 Investment"
YOY = "+0.0%;-0.0%;0.0%"
M = []
add = lambda *a, **k: M.append(measure(*a, **k))

add("Permits", "COUNTROWS ( FactPermits )", "#,0", F_CORE, "Number of permit applications")
add("Est. Construction Value", "SUM ( FactPermits[EstProjectCost] )", "$#,0", F_CORE,
    "Sum of applicant-estimated project cost")
add("Median Project Value", "MEDIAN ( FactPermits[EstProjectCost] )", "$#,0", F_CORE)
add("Avg Value per Permit", "DIVIDE ( [Est. Construction Value], CALCULATE ( [Permits], NOT ISBLANK ( FactPermits[EstProjectCost] ) ) )", "$#,0", F_CORE)
add("Housing Units", "SUM ( FactPermits[HousingUnits] )", "#,0", F_CORE, "Housing units on all applications")
add("Housing Units (Issued)", "CALCULATE ( [Housing Units], NOT ISBLANK ( FactPermits[IssuedDate] ) )", "#,0", F_CORE,
    "Housing units on permits that were issued, dated by application")
add("Suite Units", 'CALCULATE ( [Housing Units (Issued)], DimPermitType[HousingForm] IN { "Secondary suite", "Backyard suite" } )', "#,0", F_CORE)
add("Data As Of", "CALCULATE ( MAX ( FactPermits[AppliedDate] ), REMOVEFILTERS () )", "mmm d, yyyy", F_CORE)
add("Data As Of Label",
    '"City of Calgary Open Data  ·  permit applications Jan 2016 – " & FORMAT ( [Data As Of], "mmm d, yyyy" )',
    None, F_CORE)

add("Selected Year", "IF ( HASONEVALUE ( DimDate[Year] ), VALUES ( DimDate[Year] ), YEAR ( [Data As Of] ) )", "0", F_TIME,
    "Year used by the YoY cards: the slicer selection, or the latest year")
for base, src in [("Permits", "[Permits]"), ("Units", "[Housing Units]"), ("Value", "[Est. Construction Value]")]:
    fmt = "$#,0" if base == "Value" else "#,0"
    add(f"{base} YTD", f"VAR y = [Selected Year]\nRETURN\n    CALCULATE ( {src}, DimDate[IsYTDComparable] = TRUE (), DimDate[Year] = y )", fmt, F_TIME)
    add(f"{base} YTD PY", f"VAR y = [Selected Year]\nRETURN\n    CALCULATE ( {src}, DimDate[IsYTDComparable] = TRUE (), DimDate[Year] = y - 1 )", fmt, F_TIME)
    add(f"{base} YoY %", f"DIVIDE ( [{base} YTD] - [{base} YTD PY], [{base} YTD PY] )", YOY, F_TIME,
        f"{base}: Jan 1 to the data cut-off day, vs the same days a year earlier")
add("YoY Label", 'VAR y = [Selected Year]\nRETURN\n    "YTD (Jan 1 – " & FORMAT ( [Data As Of], "mmm d" ) & ") " & y & " vs " & ( y - 1 )', None, F_TIME)
add("Permits 12M Avg",
    "VAR LastDay = MAX ( DimDate[Date] )\nRETURN\n    IF (\n        LastDay <= [Data As Of] && LastDay >= DATE ( 2016, 12, 31 ),\n"
    "        DIVIDE ( CALCULATE ( [Permits], DATESINPERIOD ( DimDate[Date], LastDay, -12, MONTH ) ), 12 )\n    )",
    "#,0", F_TIME, "Rolling 12-month average of monthly applications")

add("Median Days to Issue", "MEDIAN ( FactPermits[DaysToIssue] )", "0", F_PROC)
add("P90 Days to Issue", "PERCENTILE.INC ( FactPermits[DaysToIssue], 0.9 )", "0", F_PROC)
add("% Issued Within 30 Days",
    "DIVIDE (\n    CALCULATE ( [Permits], FactPermits[DaysToIssue] <= 30, NOT ISBLANK ( FactPermits[DaysToIssue] ) ),\n"
    "    CALCULATE ( [Permits], NOT ISBLANK ( FactPermits[DaysToIssue] ) )\n)", "0.0%", F_PROC)
add("Median Days to Complete", "MEDIAN ( FactPermits[DaysToComplete] )", "0", F_PROC)
add("Open Permits", 'CALCULATE ( [Permits], DimStatus[StatusGroup] = "In review / on hold" )', "#,0", F_PROC)
add("Cancellation Rate", 'DIVIDE ( CALCULATE ( [Permits], DimStatus[StatusGroup] = "Cancelled / refused / expired" ), [Permits] )', "0.0%", F_PROC)
add("Permits Issued (by issue date)", "CALCULATE ( [Permits], USERELATIONSHIP ( FactPermits[IssuedDate], DimDate[Date] ) )", "#,0", F_PROC,
    "Uses the inactive IssuedDate relationship (role-playing date)")
add("Permits Completed (by completion date)", "CALCULATE ( [Permits], USERELATIONSHIP ( FactPermits[CompletedDate], DimDate[Date] ) )", "#,0", F_PROC)
add("Net Intake", "[Permits] - [Permits Issued (by issue date)]", "#,0", F_PROC)

add("Map Latitude", "AVERAGE ( DimCommunity[Latitude] )", "0.0000", F_GEO, "Community centroid (median permit location)")
add("Map Longitude", "AVERAGE ( DimCommunity[Longitude] )", "0.0000", F_GEO)
add("Population (2019)", "SUM ( DimCommunity[Population2019] )", "#,0", F_GEO)
add("Units per 1,000 Residents", "DIVIDE ( [Housing Units (Issued)], [Population (2019)] ) * 1000", "#,0.0", F_GEO)
add("Share of City Units %", "DIVIDE ( [Housing Units (Issued)], CALCULATE ( [Housing Units (Issued)], REMOVEFILTERS ( DimCommunity ) ) )", "0.0%", F_GEO)
add("Community Rank (Permits)",
    "IF (\n    ISINSCOPE ( DimCommunity[CommunityName] ),\n    RANKX ( ALLSELECTED ( DimCommunity[CommunityName] ), [Permits], , DESC, DENSE )\n)", "0", F_GEO)
add("Community Rank (Units)",
    "IF (\n    ISINSCOPE ( DimCommunity[CommunityName] ),\n    RANKX ( ALLSELECTED ( DimCommunity[CommunityName] ), [Housing Units (Issued)], , DESC, DENSE )\n)", "0", F_GEO)

add("Value Share %", "DIVIDE ( [Est. Construction Value], CALCULATE ( [Est. Construction Value], ALLSELECTED ( DimPermitType ) ) )", "0.0%", F_INV)
add("Large Projects ($10M+)", "CALCULATE ( [Permits], FactPermits[EstProjectCost] >= 10000000 )", "#,0", F_INV)
add("Large Project Value Share %", "DIVIDE ( CALCULATE ( [Est. Construction Value], FactPermits[EstProjectCost] >= 10000000 ), [Est. Construction Value] )", "0.0%", F_INV)
add("Value per New Housing Unit",
    "VAR NewHousing =\n    FILTER (\n        FactPermits,\n        FactPermits[HousingUnits] > 0\n"
    "            && NOT ISBLANK ( FactPermits[EstProjectCost] )\n            && RELATED ( DimPermitType[WorkClassGroup] ) = \"New\"\n    )\n"
    "RETURN\n    DIVIDE ( SUMX ( NewHousing, FactPermits[EstProjectCost] ), SUMX ( NewHousing, FactPermits[HousingUnits] ) )",
    "$#,0", F_INV, "Estimated cost per housing unit on new residential permits")
add("Contractor Rank",
    "IF (\n    ISINSCOPE ( FactPermits[Contractor] ),\n    RANKX ( ALLSELECTED ( FactPermits[Contractor] ), [Est. Construction Value], , DESC, DENSE )\n)", "0", F_INV)

# ---------- tables -----------------------------------------------------------
fact_m = '''let
    Source = Parquet.Document(File.Contents(DataFolder & "fact_permits.parquet")),
    Typed = Table.TransformColumnTypes(Source, {
        {"AppliedDate", type date}, {"IssuedDate", type date}, {"CompletedDate", type date},
        {"PermitTypeKey", Int64.Type}, {"HousingUnits", Int64.Type}, {"EstProjectCost", Currency.Type},
        {"TotalSqFt", Int64.Type}, {"DaysToIssue", Int64.Type}, {"DaysToComplete", Int64.Type},
        {"WeeksToIssueSort", Int64.Type}, {"Latitude", type number}, {"Longitude", type number}}),
    // cost bands are stored as "3 $100K-500K": split the prefix into a sort column
    SortCol = Table.AddColumn(Typed, "CostBandSort", each Number.From(Text.Start([CostBand], 1)), Int64.Type),
    Label = Table.TransformColumns(SortCol, {{"CostBand", each Text.AfterDelimiter(_, " "), type text}})
in
    Label'''
fact_cols = [
    column("PermitNum", "string"),
    column("AppliedDate", "dateTime", "yyyy-mm-dd"),
    column("IssuedDate", "dateTime", "yyyy-mm-dd"),
    column("CompletedDate", "dateTime", "yyyy-mm-dd"),
    column("PermitTypeKey", "int64", "0", hidden=True),
    column("CommunityCode", "string", hidden=True),
    column("Status", "string", hidden=True),
    column("Contractor", "string"),
    column("HousingUnits", "int64", "#,0", summarize="sum"),
    column("EstProjectCost", "decimal", "$#,0", summarize="sum"),
    column("TotalSqFt", "int64", "#,0", summarize="sum"),
    column("DaysToIssue", "int64", "0"),
    column("DaysToComplete", "int64", "0"),
    column("WeeksToIssue", "string", sort_by="WeeksToIssueSort"),
    column("WeeksToIssueSort", "int64", "0", hidden=True),
    column("CostBand", "string", sort_by="CostBandSort"),
    column("CostBandSort", "int64", "0", hidden=True),
    column("Latitude", "double", category="Latitude"),
    column("Longitude", "double", category="Longitude"),
]
write(SM / "definition/tables/FactPermits.tmdl", table("FactPermits", fact_cols, m_partition("FactPermits", fact_m), "\n".join(M)))

com_types = [("CommunityCode", "type text"), ("CommunityName", "type text"), ("CitySector", "type text"),
             ("CommunityClass", "type text"), ("EraBuilt", "type text"), ("GrowthStage", "type text"),
             ("Population2019", "Int64.Type"), ("Dwellings2019", "Int64.Type"), ("Latitude", "type number"),
             ("Longitude", "type number"), ("MapLocation", "type text")]
com_cols = [column("CommunityCode", "string", key=True), column("CommunityName", "string"),
            column("CitySector", "string"), column("CommunityClass", "string"), column("EraBuilt", "string"),
            column("GrowthStage", "string"), column("Population2019", "int64", "#,0", summarize="sum"),
            column("Dwellings2019", "int64", "#,0", summarize="sum"),
            column("Latitude", "double", category="Latitude"), column("Longitude", "double", category="Longitude"),
            column("MapLocation", "string", category="Place")]
write(SM / "definition/tables/DimCommunity.tmdl",
      table("DimCommunity", com_cols, m_partition("DimCommunity", csv_m("dim_community.csv", com_types))))

pt_names = ["PermitType", "PermitTypeMapped", "PermitClass", "PermitClassGroup", "Sector", "WorkClass",
            "WorkClassGroup", "WorkClassMapped", "HousingForm"]
pt_cols = [column("PermitTypeKey", "int64", "0", key=True, hidden=True)] + [column(c, "string") for c in pt_names]
write(SM / "definition/tables/DimPermitType.tmdl",
      table("DimPermitType", pt_cols, m_partition("DimPermitType", csv_m(
          "dim_permit_type.csv", [("PermitTypeKey", "Int64.Type")] + [(c, "type text") for c in pt_names]))))

st_cols = [column("Status", "string", key=True), column("StatusGroup", "string", sort_by="StatusGroupSort"),
           column("StatusGroupSort", "int64", "0", hidden=True)]
write(SM / "definition/tables/DimStatus.tmdl",
      table("DimStatus", st_cols, m_partition("DimStatus", csv_m(
          "dim_status.csv", [("Status", "type text"), ("StatusGroup", "type text"), ("StatusGroupSort", "Int64.Type")]))))

date_m = '''let
    Dates = List.Dates(#date(2016, 1, 1), Duration.Days(#date(2026, 12, 31) - #date(2016, 1, 1)) + 1, #duration(1, 0, 0, 0)),
    Base = Table.FromList(Dates, Splitter.SplitByNothing(), type table [Date = date]),
    Year = Table.AddColumn(Base, "Year", each Date.Year([Date]), Int64.Type),
    Quarter = Table.AddColumn(Year, "Quarter", each "Q" & Text.From(Date.QuarterOfYear([Date])), type text),
    MonthNum = Table.AddColumn(Quarter, "Month Num", each Date.Month([Date]), Int64.Type),
    Month = Table.AddColumn(MonthNum, "Month", each Date.ToText([Date], "MMM", "en-US"), type text),
    MonthStart = Table.AddColumn(Month, "Month Start", each Date.StartOfMonth([Date]), type date)
in
    MonthStart'''
ytd_dax = ("VAR Cutoff = CALCULATE ( MAX ( FactPermits[AppliedDate] ), REMOVEFILTERS () )\nRETURN\n"
           "    MONTH ( DimDate[Date] ) < MONTH ( Cutoff )\n"
           "        || ( MONTH ( DimDate[Date] ) = MONTH ( Cutoff ) && DAY ( DimDate[Date] ) <= DAY ( Cutoff ) )")
ytd_expr = "\n" + "\n".join(T * 3 + ln for ln in ytd_dax.splitlines())
date_cols = [column("Date", "dateTime", "yyyy-mm-dd", key=True), column("Year", "int64", "0"),
             column("Quarter", "string"), column("Month Num", "int64", "0", hidden=True),
             column("Month", "string", sort_by="Month Num"), column("Month Start", "dateTime", "mmm yyyy"),
             f"{T}/// TRUE for Jan 1 to the data cut-off day in every year (like-for-like YoY)\n"
             + column("IsYTDComparable", "boolean", expr=ytd_expr)]
write(SM / "definition/tables/DimDate.tmdl",
      table("DimDate", date_cols, m_partition("DimDate", date_m), data_category="Time"))

rels = [("FactPermits", "AppliedDate", "DimDate", "Date", True),
        ("FactPermits", "IssuedDate", "DimDate", "Date", False),
        ("FactPermits", "CompletedDate", "DimDate", "Date", False),
        ("FactPermits", "CommunityCode", "DimCommunity", "CommunityCode", True),
        ("FactPermits", "PermitTypeKey", "DimPermitType", "PermitTypeKey", True),
        ("FactPermits", "Status", "DimStatus", "Status", True)]
rel_txt = ""
for ft, fc, tt, tc, active in rels:
    rel_txt += f"relationship {stable_id(ft, fc, tt)}\n"
    if not active:
        rel_txt += f"{T}isActive: false\n"
    rel_txt += f"{T}fromColumn: {ft}.{q(fc)}\n{T}toColumn: {tt}.{q(tc)}\n\n"
write(SM / "definition/relationships.tmdl", rel_txt)

write(SM / "definition/expressions.tmdl",
      f'expression DataFolder = "{DATA_FOLDER}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n')
write(SM / "definition/database.tmdl", "database\n\tcompatibilityLevel: 1601\n")
write(SM / "definition/model.tmdl", """model Model
	culture: en-US
	defaultPowerBIDataSourceVersion: powerBI_V3
	discourageImplicitMeasures
	sourceQueryCulture: en-US
	dataAccessOptions
		legacyRedirects
		returnErrorValuesAsNull

ref table FactPermits
ref table DimDate
ref table DimCommunity
ref table DimPermitType
ref table DimStatus
""")
wjson(SM / "definition.pbism", {"$schema": f"{SCHEMA}/item/semanticModel/definitionProperties/1.0.0/schema.json",
                                 "version": "4.2", "settings": {}})
wjson(SM / ".platform", {"$schema": f"{SCHEMA}/gitIntegration/platformProperties/2.0.0/schema.json",
                         "metadata": {"type": "SemanticModel", "displayName": NAME},
                         "config": {"version": "2.0", "logicalId": str(stable_id("sm"))}})

# =============================================================================
# REPORT (PBIR)
# =============================================================================
VC = f"{SCHEMA}/item/report/definition/visualContainer/2.0.0/schema.json"


def lit(v):
    if isinstance(v, bool):
        s = "true" if v else "false"
    elif isinstance(v, int):
        s = f"{v}L"
    elif isinstance(v, float):
        s = f"{v}D"
    else:
        s = "'" + str(v).replace("'", "''") + "'"
    return {"expr": {"Literal": {"Value": s}}}


def col(entity, prop):
    return {"Column": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}}


def meas(prop, entity="FactPermits"):
    return {"Measure": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}}


def proj(field, active=None, display=None):
    kind = "Measure" if "Measure" in field else "Column"
    e = field[kind]["Expression"]["SourceRef"]["Entity"]
    p = field[kind]["Property"]
    out = {"field": field, "queryRef": f"{e}.{p}", "nativeQueryRef": p}
    if active is not None:
        out["active"] = active
    if display:
        out["displayName"] = display
    return out


def cond_field(field, alias):
    kind = "Measure" if "Measure" in field else "Column"
    return {kind: {"Expression": {"SourceRef": {"Source": alias}}, "Property": field[kind]["Property"]}}


def filt_measure(field, kind, value):
    """Visual filter on a measure, e.g. Contractor Rank <= 15. kind: 0 =, 1 >, 2 >=, 3 <, 4 <="""
    ent = field["Measure"]["Expression"]["SourceRef"]["Entity"]
    return {"name": "f" + stable_id(json.dumps(field), str(kind), str(value)).hex[:18], "field": field, "type": "Advanced",
            "filter": {"Version": 2, "From": [{"Name": "m", "Entity": ent, "Type": 0}],
                       "Where": [{"Condition": {"Comparison": {"ComparisonKind": kind, "Left": cond_field(field, "m"),
                                                              "Right": {"Literal": {"Value": f"{value}L"}}}}}]},
            "howCreated": "User"}


def filt_column_cmp(field, kind, value):
    ent = field["Column"]["Expression"]["SourceRef"]["Entity"]
    return {"name": "f" + stable_id(json.dumps(field), str(kind), str(value)).hex[:18], "field": field, "type": "Advanced",
            "filter": {"Version": 2, "From": [{"Name": "c", "Entity": ent, "Type": 0}],
                       "Where": [{"Condition": {"Comparison": {"ComparisonKind": kind, "Left": cond_field(field, "c"),
                                                              "Right": {"Literal": {"Value": f"{value}L"}}}}}]},
            "howCreated": "User"}


def filt_not_in(field, values, include_null=False):
    ent = field["Column"]["Expression"]["SourceRef"]["Entity"]
    vals = [[{"Literal": {"Value": "'" + v.replace("'", "''") + "'"}}] for v in values]
    if include_null:
        vals.append([{"Literal": {"Value": "null"}}])
    return {"name": "f" + stable_id(json.dumps(field), *values).hex[:18], "field": field, "type": "Categorical",
            "filter": {"Version": 2, "From": [{"Name": "c", "Entity": ent, "Type": 0}],
                       "Where": [{"Condition": {"Not": {"Expression": {"In": {
                           "Expressions": [cond_field(field, "c")], "Values": vals}}}}}]},
            "howCreated": "User"}


def title_objs(text, subtitle=None):
    props = {"show": lit(True), "text": text if isinstance(text, dict) else lit(text), "fontSize": lit(12.0), "bold": lit(True)}
    out = {"title": [{"properties": props}]}
    if subtitle:
        out["subTitle"] = [{"properties": {"show": lit(True), "text": subtitle if isinstance(subtitle, dict) else lit(subtitle)}}]
    return out


class Page:
    def __init__(self, pid, display):
        self.pid, self.display, self.visuals, self.z = pid, display, [], 0

    def add(self, vid, vtype, pos, roles=None, title=None, subtitle=None, objects=None, sort=None,
            filters=None, container=None, extra=None):
        x, y, w, h = pos
        self.z += 1000
        visual = {"visualType": vtype}
        if roles:
            qs = {}
            for role, fields in roles.items():
                qs[role] = {"projections": [proj(f) if not isinstance(f, tuple) else proj(*f) for f in fields]}
            visual["query"] = {"queryState": qs}
            if sort:
                visual["query"]["sortDefinition"] = {"sort": [{"field": f, "direction": d} for f, d in sort]}
        if objects:
            visual["objects"] = objects
        vco = {}
        if title:
            vco.update(title_objs(title, subtitle))
        elif vtype not in ("textbox",):
            vco["title"] = [{"properties": {"show": lit(False)}}]
        if container:
            vco.update(container)
        if vco:
            visual["visualContainerObjects"] = vco
        if extra:
            visual.update(extra)
        visual["drillFilterOtherVisuals"] = True
        v = {"$schema": VC, "name": vid,
             "position": {"x": x, "y": y, "z": self.z, "height": h, "width": w, "tabOrder": self.z},
             "visual": visual}
        if filters:
            v["filterConfig"] = {"filters": filters}
        self.visuals.append(v)


def header(page, title, slicers):
    page.add(f"{page.pid}_title", "textbox", (16, 4, 820, 46), objects={"general": [{"properties": {"paragraphs": [
        {"textRuns": [{"value": title, "textStyle": {"fontFamily": "Segoe UI Semibold", "fontSize": "18pt", "color": "#191919"}}]}]}}]},
        container={"background": [{"properties": {"show": lit(False)}}], "padding": [{"properties": {"top": lit(0.0), "bottom": lit(0.0)}}]})
    page.add(f"{page.pid}_asof", "card", (16, 46, 820, 28), roles={"Values": [meas("Data As Of Label")]},
             objects={"labels": [{"properties": {"fontSize": lit(10.0), "color": {"solid": {"color": lit("#666666")}}}}],
                      "categoryLabels": [{"properties": {"show": lit(False)}}]},
             container={"background": [{"properties": {"show": lit(False)}}]})
    w, gap = 140, 8
    x = 1264 - len(slicers) * w - (len(slicers) - 1) * gap
    for i, (fld, label) in enumerate(slicers):
        page.add(f"{page.pid}_slicer{i}", "slicer", (x + i * (w + gap), 4, w, 70), roles={"Values": [(fld, None, label)]},
                 objects={"data": [{"properties": {"mode": lit("Dropdown")}}],
                          "header": [{"properties": {"show": lit(True), "fontSize": lit(9.0)}}]})


def kpis(page, vid, pos, measures, title=None, subtitle=None):
    data = [(meas(m), None, None) if isinstance(m, str) else (meas(m[0]), None, m[1]) for m in measures]
    page.add(vid, "cardVisual", pos, roles={"Data": data}, title=title, subtitle=subtitle,
             objects={"layout": [{"properties": {"columnCount": lit(len(measures)), "style": lit("Cards"),
                                                 "orientation": lit(0.0)}}],
                      "value": [{"properties": {"fontSize": lit(24.0)}, "selector": {"id": "default"}}]})


C = lambda e, p: col(e, p)
YEAR, MONTH = C("DimDate", "Year"), C("DimDate", "Month Start")
SECTOR, CITYSECTOR = C("DimPermitType", "Sector"), C("DimCommunity", "CitySector")
HOUSING, GROWTH = C("DimPermitType", "HousingForm"), C("DimCommunity", "GrowthStage")
COMMUNITY = C("DimCommunity", "CommunityName")
CONTRACTOR = C("FactPermits", "Contractor")
desc = lambda f: (f, "Descending")
asc = lambda f: (f, "Ascending")
ROW1, ROW2, H = 186, 455, 257  # chart rows below the KPI band (y 80-174)

pages = []

# ---- Page 1: Overview -------------------------------------------------------
p = Page("overview", "Overview")
header(p, "Calgary Building Permits, 2016–2026", [(YEAR, "Year"), (SECTOR, "Sector"), (CITYSECTOR, "City sector")])
kpis(p, "ov_kpi", (16, 80, 744, 94), [("Permits", "Permits"), ("Est. Construction Value", "Est. value"),
                                     ("Housing Units (Issued)", "Housing units"), ("Median Days to Issue", "Median days to issue")])
kpis(p, "ov_yoy", (772, 80, 492, 94), [("Permits YoY %", "Permits"), ("Units YoY %", "Housing units"), ("Value YoY %", "Est. value")],
     title={"expr": meas("YoY Label")})
p.add("ov_trend", "lineClusteredColumnComboChart", (16, ROW1, 772, H),
      roles={"Category": [MONTH], "Y": [(meas("Permits"), None, "Applications")], "Y2": [(meas("Permits 12M Avg"), None, "12-month average")]},
      title="Monthly permit applications, with 12-month average",
      objects={"valueAxis": [{"properties": {"secShow": lit(False)}}]})
p.add("ov_value", "columnChart", (16, ROW2, 772, H),
      roles={"Category": [YEAR], "Series": [SECTOR], "Y": [meas("Est. Construction Value")]},
      title="Estimated construction value by year", sort=[asc(YEAR)])
p.add("ov_work", "barChart", (800, ROW1, 464, 200),
      roles={"Category": [C("DimPermitType", "WorkClassGroup")], "Series": [SECTOR], "Y": [meas("Permits")]},
      title="Permits by type of work", sort=[desc(meas("Permits"))],
      filters=[filt_not_in(C("DimPermitType", "WorkClassGroup"), ["Unspecified"])])
p.add("ov_comm", "clusteredBarChart", (800, ROW1 + 212, 464, 314),
      roles={"Category": [COMMUNITY], "Y": [meas("Permits")]},
      title="Top 10 communities by permits", sort=[desc(meas("Permits"))],
      filters=[filt_measure(meas("Community Rank (Permits)"), 4, 10)],
      objects={"labels": [{"properties": {"show": lit(True)}}], "valueAxis": [{"properties": {"show": lit(False)}}]})
pages.append(p)

# ---- Page 2: Housing supply --------------------------------------------------
p = Page("housing", "Housing Supply")
header(p, "Apartments and suites are reshaping housing supply", [(YEAR, "Year"), (GROWTH, "Growth stage")])
kpis(p, "hs_kpi", (16, 80, 1248, 94), [("Housing Units (Issued)", "Housing units (issued permits)"), ("Units YoY %", "Units YoY (YTD)"),
                                      ("Suite Units", "Secondary + backyard suites"), ("Value per New Housing Unit", "Est. value per new unit")])
no_other = [filt_not_in(HOUSING, ["Other"])]
p.add("hs_stack", "columnChart", (16, ROW1, 772, H), roles={"Category": [YEAR], "Series": [HOUSING], "Y": [meas("Housing Units (Issued)")]},
      title="Housing units on issued permits, by form", sort=[asc(YEAR)], filters=no_other)
p.add("hs_mix", "hundredPercentStackedColumnChart", (800, ROW1, 464, H),
      roles={"Category": [YEAR], "Series": [HOUSING], "Y": [meas("Housing Units (Issued)")]},
      title="Housing mix (% of units, same colours)", sort=[asc(YEAR)], filters=no_other,
      objects={"legend": [{"properties": {"show": lit(False)}}]})
p.add("hs_sector", "barChart", (16, ROW2, 772, H),
      roles={"Category": [CITYSECTOR], "Series": [GROWTH], "Y": [meas("Housing Units (Issued)")]},
      title="Units by city sector and community growth stage", sort=[desc(meas("Housing Units (Issued)"))],
      filters=[filt_not_in(GROWTH, ["Unknown", "Future"])])
p.add("hs_suites", "lineChart", (800, ROW2, 464, H),
      roles={"Category": [YEAR], "Series": [HOUSING], "Y": [meas("Housing Units (Issued)")]},
      title="Secondary and backyard suites took off after 2018", sort=[asc(YEAR)],
      filters=[filt_not_in(HOUSING, ["Other", "Single detached", "Semi-detached / duplex", "Townhouse / rowhouse", "Apartment / condo"])])
pages.append(p)

# ---- Page 3: Growth map ------------------------------------------------------
p = Page("growth", "Where Calgary Is Growing")
header(p, "Growth is on the edges; infill is in the inner city", [(YEAR, "Year"), (HOUSING, "Housing form"), (GROWTH, "Growth stage")])
p.add("gr_map", "scatterChart", (16, 80, 560, 632),
      roles={"Category": [COMMUNITY], "Series": [GROWTH], "X": [meas("Map Longitude")], "Y": [meas("Map Latitude")],
             "Size": [(meas("Housing Units (Issued)"), None, "Housing units")]},
      title="Map: new housing units by community", subtitle="Each bubble is a community, placed at its permits' median location; size = units",
      filters=[filt_measure(meas("Housing Units (Issued)"), 1, 0), filt_not_in(GROWTH, ["Unknown", "Future"])],
      objects={"categoryAxis": [{"properties": {"show": lit(False), "gridlineShow": lit(False), "start": lit(-114.33), "end": lit(-113.85)}}],
               "valueAxis": [{"properties": {"show": lit(False), "gridlineShow": lit(False), "start": lit(50.84), "end": lit(51.22)}}],
               "bubbles": [{"properties": {"bubbleSize": lit(-20.0)}}]})
p.add("gr_tree", "treemap", (588, 80, 676, 290),
      roles={"Group": [CITYSECTOR], "Values": [meas("Housing Units (Issued)")]},
      title="Units by city sector", filters=[filt_not_in(CITYSECTOR, ["Unknown"])],
      objects={"legend": [{"properties": {"show": lit(False)}}], "labels": [{"properties": {"show": lit(True)}}]})
p.add("gr_table", "tableEx", (588, 382, 676, 330),
      roles={"Values": [(COMMUNITY, None, "Community"), (C("DimCommunity", "CitySector"), None, "Sector"),
                        (meas("Housing Units (Issued)"), None, "Units"), (meas("Units per 1,000 Residents"), None, "Units per 1,000 residents"),
                        (meas("Share of City Units %"), None, "Share of city")]},
      title="Infill hot spots: established communities, 5,000+ residents", sort=[desc(meas("Units per 1,000 Residents"))],
      filters=[filt_measure(meas("Population (2019)"), 2, 5000), filt_not_in(GROWTH, ["Developing", "Complete", "Future", "Unknown"])],
      objects={"total": [{"properties": {"totals": lit(False)}}]})
pages.append(p)

# ---- Page 4: Processing ------------------------------------------------------
p = Page("processing", "Permit Processing")
header(p, "Permits now take 2–3× longer to issue than before 2020", [(YEAR, "Year"), (C("DimPermitType", "PermitType"), "Permit type")])
kpis(p, "pr_kpi", (16, 80, 1248, 94), [("Median Days to Issue", "Median days to issue"), ("P90 Days to Issue", "90th percentile days"),
                                      ("% Issued Within 30 Days", "Issued within 30 days"), ("Open Permits", "Open (in review / on hold)"),
                                      ("Cancellation Rate", "Cancelled / refused / expired")])
p.add("pr_days", "lineChart", (16, ROW1, 772, H), roles={"Category": [YEAR], "Y": [(meas("Median Days to Issue"), None, "Median"), (meas("P90 Days to Issue"), None, "90th percentile")]},
      title="Days from application to issue, by year applied", sort=[asc(YEAR)],
      objects={"labels": [{"properties": {"show": lit(True)}}]})
p.add("pr_flow", "lineChart", (800, ROW1, 464, H),
      roles={"Category": [MONTH], "Y": [(meas("Permits"), None, "Applications"), (meas("Permits Issued (by issue date)"), None, "Issued")]},
      title="Applications vs permits issued, by month", filters=[filt_column_cmp(YEAR, 2, 2017)])
p.add("pr_type", "clusteredBarChart", (16, ROW2, 620, H), roles={"Category": [C("DimPermitType", "PermitType")],
      "Y": [(meas("Median Days to Issue"), None, "Median"), (meas("P90 Days to Issue"), None, "90th percentile")]},
      title="Days to issue by permit type", sort=[desc(meas("Median Days to Issue"))],
      filters=[filt_not_in(C("DimPermitType", "PermitType"), ["Environmental Restoration Permit"])],
      objects={"labels": [{"properties": {"show": lit(True)}}]})
p.add("pr_hist", "columnChart", (648, ROW2, 616, H), roles={"Category": [C("FactPermits", "WeeksToIssue")], "Y": [meas("Permits")]},
      title="Weeks from application to issue (all permits)", sort=[asc(C("FactPermits", "WeeksToIssue"))],
      filters=[filt_not_in(C("FactPermits", "WeeksToIssue"), [], include_null=True)])
pages.append(p)

# ---- Page 5: Investment ------------------------------------------------------
p = Page("investment", "Investment & Contractors")
header(p, "0.4% of permits carry 37.5% of construction value", [(YEAR, "Year"), (SECTOR, "Sector")])
kpis(p, "in_kpi", (16, 80, 1248, 94), [("Est. Construction Value", "Est. construction value"), ("Median Project Value", "Median project"),
                                      ("Large Projects ($10M+)", "Projects $10M+"), ("Large Project Value Share %", "Value share of $10M+ projects")])
p.add("in_band", "columnChart", (16, ROW1, 420, H), roles={"Category": [C("FactPermits", "CostBand")], "Y": [meas("Est. Construction Value")]},
      title="Value by project size", sort=[asc(C("FactPermits", "CostBand"))],
      filters=[filt_not_in(C("FactPermits", "CostBand"), ["Not reported"])])
p.add("in_tree", "decompositionTreeVisual", (448, ROW1, 816, H),
      roles={"Analyze": [meas("Est. Construction Value")],
             "ExplainBy": [(SECTOR, True), (C("DimPermitType", "PermitClassGroup"), True),
                           (C("DimPermitType", "WorkClass"), False), (CITYSECTOR, False)]},
      title="What drives construction value? (click + to drill further)",
      objects={"tree": [{"properties": {"effectiveBarsPerLevel": lit(4)}}]},
      extra={"expansionStates": [{
          "roles": ["ExplainBy"],
          "levels": [
              {"queryRefs": ["DimPermitType.Sector"], "isCollapsed": True, "isPinned": True,
               "identityKeys": [col("DimPermitType", "Sector")]},
              {"queryRefs": ["DimPermitType.PermitClassGroup"], "isCollapsed": True, "isPinned": True},
              {"queryRefs": ["DimPermitType.WorkClass"], "isCollapsed": True},
              {"queryRefs": ["DimCommunity.CitySector"], "isCollapsed": True}],
          "root": {"children": [{"identityValues": [{"Literal": {"Value": "'Residential'"}}], "isToggled": True}]}}]})
not_listed = filt_not_in(CONTRACTOR, ["NOT LISTED"])
p.add("in_contr", "tableEx", (16, ROW2, 620, H),
      roles={"Values": [(meas("Contractor Rank"), None, "#"), CONTRACTOR, meas("Permits"), (meas("Est. Construction Value"), None, "Est. value"),
                        (meas("Avg Value per Permit"), None, "Avg per permit")]},
      title="Top 15 contractors by estimated value", sort=[asc(meas("Contractor Rank"))],
      filters=[not_listed, filt_measure(meas("Contractor Rank"), 4, 15)],
      objects={"total": [{"properties": {"totals": lit(False)}}]})
p.add("in_scatter", "scatterChart", (648, ROW2, 616, H),
      roles={"Category": [CONTRACTOR], "X": [meas("Permits")], "Y": [meas("Est. Construction Value")]},
      title="Home builders win on volume, commercial builders on value",
      subtitle="Top 40 contractors · x = permits, y = estimated value",
      filters=[not_listed, filt_measure(meas("Contractor Rank"), 4, 40)])
pages.append(p)

# ---- write report files ------------------------------------------------------
for pg in pages:
    base = RP / "definition/pages" / pg.pid
    wjson(base / "page.json", {"$schema": f"{SCHEMA}/item/report/definition/page/1.4.0/schema.json",
                               "name": pg.pid, "displayName": pg.display, "displayOption": "FitToPage",
                               "height": 720, "width": 1280})
    for v in pg.visuals:
        wjson(base / "visuals" / v["name"] / "visual.json", v)
wjson(RP / "definition/pages/pages.json", {"$schema": f"{SCHEMA}/item/report/definition/pagesMetadata/1.0.0/schema.json",
                                          "pageOrder": [pg.pid for pg in pages], "activePageName": pages[0].pid})
wjson(RP / "definition/version.json", {"$schema": f"{SCHEMA}/item/report/definition/versionMetadata/1.0.0/schema.json",
                                       "version": "2.0.0"})
theme_src = PBI / "theme" / "calgary_permits_theme.json"
base_theme = Path(__file__).resolve().parent / "assets" / "CY24SU10.json"
(RP / "StaticResources/RegisteredResources").mkdir(parents=True, exist_ok=True)
(RP / "StaticResources/SharedResources/BaseThemes").mkdir(parents=True, exist_ok=True)
shutil.copy(theme_src, RP / "StaticResources/RegisteredResources/calgary_permits_theme.json")
shutil.copy(base_theme, RP / "StaticResources/SharedResources/BaseThemes/CY24SU10.json")
wjson(RP / "definition/report.json", {
    "$schema": f"{SCHEMA}/item/report/definition/report/1.3.0/schema.json",
    "layoutOptimization": "None",
    "themeCollection": {
        "baseTheme": {"name": "CY24SU10", "reportVersionAtImport": "5.61", "type": "SharedResources"},
        "customTheme": {"name": "calgary_permits_theme.json", "reportVersionAtImport": "5.61", "type": "RegisteredResources"}},
    "resourcePackages": [
        {"name": "SharedResources", "type": "SharedResources",
         "items": [{"name": "CY24SU10", "path": "BaseThemes/CY24SU10.json", "type": "BaseTheme"}]},
        {"name": "RegisteredResources", "type": "RegisteredResources",
         "items": [{"name": "calgary_permits_theme.json", "path": "calgary_permits_theme.json", "type": "CustomTheme"}]}],
    "settings": {"useStylableVisualContainerHeader": True, "exportDataMode": "AllowSummarized",
                 "defaultDrillFilterOtherVisuals": True, "allowChangeFilterTypes": True, "useEnhancedTooltips": True}})
wjson(RP / "definition.pbir", {"$schema": f"{SCHEMA}/item/report/definitionProperties/1.0.0/schema.json",
                               "version": "4.0", "datasetReference": {"byPath": {"path": f"../{NAME}.SemanticModel"}}})
wjson(RP / ".platform", {"$schema": f"{SCHEMA}/gitIntegration/platformProperties/2.0.0/schema.json",
                         "metadata": {"type": "Report", "displayName": NAME},
                         "config": {"version": "2.0", "logicalId": str(stable_id("report"))}})
wjson(PBI / f"{NAME}.pbip", {"$schema": f"{SCHEMA}/pbip/pbipProperties/1.0.0/schema.json", "version": "1.0",
                             "artifacts": [{"report": {"path": f"{NAME}.Report"}}],
                             "settings": {"enableAutoRecovery": True}})
n = sum(len(pg.visuals) for pg in pages)
print(f"PBIP written: {len(pages)} pages, {n} visuals, {len(M)} measures | DataFolder = {DATA_FOLDER}")
