"""Diagnostic maps remain optional and consume existing native GTSMR results."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false

import io
import json
from pathlib import Path

import pytest

from pmp_toolkit.data.registry import RegistrySet
from pmp_toolkit.rainfall.gtsmr_spatial import SelectedGrossDepth, TAFSubarea, distribute_from_registry, distribute_taf
from pmp_toolkit.spatial_plotting import gtsmr_spatial_figure
from pmp_toolkit.spatial_reporting import gtsmr_spatial_report_data
from tests.test_gtsmr_registry import install_fixture


@pytest.mark.parametrize("normalize", [False, True])
def test_gtsmr_map_stage_crs_and_editable_figure(tmp_path: Path, normalize: bool) -> None:
    _, registry = install_fixture(tmp_path, tmp_path / "installed", profile="spatial", crs="EPSG:4283")
    parent = "POLYGON ((140 -30,140.01 -30,140.01 -30.004,140.01 -30.01,140 -30.01,140 -30.004,140 -30))"
    children = (
        ("north", "POLYGON ((140 -30,140.01 -30,140.01 -30.004,140 -30.004,140 -30))"),
        ("south", "POLYGON ((140 -30.004,140.01 -30.004,140.01 -30.01,140 -30.01,140 -30.004))"),
    )
    result = distribute_from_registry(
        RegistrySet((registry,)),
        SelectedGrossDepth(86400, 125, "synthetic depth", "synthetic scenario"),
        catchment_wkt=parent,
        subareas=children,
        crs="EPSG:4283",
        normalization_reference="synthetic normalization" if normalize else None,
    )
    figure = gtsmr_spatial_figure(result, event_reference="synthetic", stage="raw", output_crs="EPSG:28355")
    assert "scenario raw" in figure.axes[0].get_title()
    assert "metre" in figure.axes[0].get_xlabel()
    assert len(figure.axes[0].patches) == len(result.distribution.subareas)
    assert any("EPSG:28355" in text.get_text() for text in figure.axes[0].texts)
    figure.axes[0].set_title("Caller controlled")
    png = io.BytesIO()
    figure.savefig(png, format="png")
    assert png.getvalue().startswith(b"\x89PNG")
    if normalize:
        normalized = gtsmr_spatial_figure(result, event_reference="synthetic", stage="normalized")
        assert "scenario normalized" in normalized.axes[0].get_title()
        assert "Longitude" in normalized.axes[0].get_xlabel()
    else:
        with pytest.raises(ValueError, match="No recorded"):
            gtsmr_spatial_figure(result, event_reference="synthetic", stage="normalized")


@pytest.mark.parametrize("normalize", [False, True])
def test_raw_taf_nonclosure_is_diagnostic_and_normalization_does_not_adopt(normalize: bool) -> None:
    result = distribute_taf(
        SelectedGrossDepth(86400, 100, "synthetic parent"),
        3,
        1.25,
        (TAFSubarea("a", 1, 1), TAFSubarea("b", 2, 1.5)),
        normalization_reference="synthetic normalization" if normalize else None,
    )
    report = gtsmr_spatial_report_data(result, event_reference="diagnostic event")
    manifest = json.loads(report.manifest_json)
    assert manifest["raw_depth_use"] == "diagnostic_only"
    assert manifest["adoption_status"] == "not_established_by_report"
    assert manifest["distribution"]["raw_volume_imbalance_m3"] == result.raw_volume_imbalance_m3 != 0
    assert manifest["distribution"]["target_volume_m3"] == result.target_volume_m3
    assert manifest["distribution"]["normalization_factor"] == result.normalization_factor
    assert manifest["distribution"]["normalized_volume_m3"] == result.normalized_volume_m3
    assert manifest["spatial_use"] == ("normalized_candidate_review_required" if normalize else "diagnostic_only")
