"""Typed prepared climate and seasonal JSON resources; no embedded source values."""

from pmp_toolkit.core.validation import json_array as _array
from pmp_toolkit.core.validation import json_object
from pmp_toolkit.data.contract import IncompatibleResource
from pmp_toolkit.data.registry import Registry
from pmp_toolkit.rainfall.climate import Evidence, Period, ProjectionRow, ProjectionTable, RateRow, RateTable
from pmp_toolkit.rainfall.seasonal import MonthlyFactor, MonthlyFactors

RATE_ID = "arr.climate.rainfall-rates"
RATE_SCHEMA = "arr.climate.rainfall-rates-v1"
PROJECTION_ID = "arr.climate.global-warming"
PROJECTION_SCHEMA = "arr.climate.global-warming-v1"
MONTHLY_ID = "gsdm.monthly-moisture"
MONTHLY_SCHEMA = "gsdm.monthly-moisture-v1"

# ARR v4.2 Table 1.6.2 axes only. No default SSP, horizon or warming.
SSPS = ("SSP1-2.6", "SSP2-4.5", "SSP3-7.0", "SSP5-8.5")
HORIZONS = (Period(2021, 2040), Period(2041, 2060), Period(2081, 2100))
ARR_REFERENCE = Period(1961, 1990)


def _record(value: object, keys: str) -> dict[str, object]:
    result = json_object(value)
    if result.keys() != set(keys.split()):
        raise ValueError("Unexpected or missing prepared resource fields")
    return result


def _integer(value: object) -> int:
    if type(value) is not int:
        raise ValueError("Expected an integer token")
    return value


def _numeric(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Expected a numeric token")
    try:
        return float(value)
    except OverflowError as exc:
        raise ValueError("Number exceeds binary64 range") from exc


def _string(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Expected a text token")
    return value


def _period(value: object) -> Period:
    row = _record(value, "start_year end_year")
    return Period(_integer(row["start_year"]), _integer(row["end_year"]))


def decode_rates(value: object, evidence: Evidence) -> RateTable:
    """Decode dimensioned rainfall scaling rates from the prepared JSON value."""
    root = _record(value, "rows")
    rows: list[RateRow] = []
    for raw in _array(root["rows"]):
        row = _record(raw, "duration_s lower central upper")
        rows.append(
            RateRow(
                _integer(row["duration_s"]),
                _numeric(row["lower"]),
                _numeric(row["central"]),
                _numeric(row["upper"]),
            )
        )
    return RateTable(tuple(rows), evidence)


def decode_projections(value: object, evidence: Evidence) -> ProjectionTable:
    """Decode global warming projections from the prepared JSON value."""
    root = _record(value, "reference_period rows")
    reference = _period(root["reference_period"])
    if reference != ARR_REFERENCE:
        raise ValueError("ARR v4.2 projection resource requires the published reference period")
    rows: list[ProjectionRow] = []
    for raw in _array(root["rows"]):
        row = _record(raw, "ssp horizon lower_c central_c upper_c")
        rows.append(
            ProjectionRow(
                _string(row["ssp"]),
                _period(row["horizon"]),
                _numeric(row["lower_c"]),
                _numeric(row["central_c"]),
                _numeric(row["upper_c"]),
            )
        )
    expected = {(ssp, horizon) for ssp in SSPS for horizon in HORIZONS}
    if {(row.ssp, row.horizon) for row in rows} != expected:
        raise ValueError("Supply the complete ARR v4.2 SSP/horizon grid")
    return ProjectionTable(reference, tuple(rows), evidence)


def decode_monthly(value: object, evidence: Evidence) -> MonthlyFactors:
    """Decode the eight GSDM Figure 7 percentages from the prepared JSON value."""
    root = _record(value, "rows")
    rows: list[MonthlyFactor] = []
    for raw in _array(root["rows"]):
        row = _record(raw, "month moisture_percent")
        rows.append(MonthlyFactor(_integer(row["month"]), _numeric(row["moisture_percent"])))
    return MonthlyFactors(tuple(rows), evidence)


def _evidence(registry: Registry, identifier: str, units: str) -> Evidence:
    item = registry.metadata(identifier)
    if item["units"] != units:
        raise IncompatibleResource(f"Unexpected units for {identifier}")
    sources = tuple(registry.source(source_id) for source_id in item["source_ids"])
    source = "; ".join(f"{entry['title']} ({entry['official_url']})" for entry in sources)
    edition = "; ".join(entry["edition"] for entry in sources)
    verification = item["verification"]
    review = (
        f"{verification['reviewer']}: {verification['evidence']} ({verification['date']})"
        if registry.distribution != "synthetic"
        else None
    )
    return Evidence(
        f"{source}; {item['locator']}",
        edition,
        review,
        registry.reference(identifier),
        registry.distribution,
    )


def load_rates(registry: Registry) -> RateTable:
    """Load the installed ARR rainfall scaling rates and resource evidence."""
    evidence = _evidence(registry, RATE_ID, "%/degC")
    return registry.json_lookup(RATE_ID, RATE_SCHEMA, lambda value: decode_rates(value, evidence))


def load_projections(registry: Registry) -> ProjectionTable:
    """Load the installed ARR global warming projections and resource evidence."""
    evidence = _evidence(registry, PROJECTION_ID, "degC")
    return registry.json_lookup(PROJECTION_ID, PROJECTION_SCHEMA, lambda value: decode_projections(value, evidence))


def load_monthly(registry: Registry) -> MonthlyFactors:
    """Load the installed GSDM Figure 7 monthly percentages and resource evidence."""
    evidence = _evidence(registry, MONTHLY_ID, "%")
    return registry.json_lookup(MONTHLY_ID, MONTHLY_SCHEMA, lambda value: decode_monthly(value, evidence))
