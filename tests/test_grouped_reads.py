"""Operation-scoped verification, native data equivalence and change detection."""

import json
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

import pytest
import rasterio  # pyright: ignore[reportMissingTypeStubs]

from pmp_toolkit.cli import main
from pmp_toolkit.data import registry as provider
from pmp_toolkit.data.contract import PackError
from pmp_toolkit.data.raster import native_point_mean, native_polygon_means
from pmp_toolkit.data.registry import RegistrySet
from pmp_toolkit.methods.gtsmr import (
    ANNUAL_EPW_ID,
    DAF_ID,
    GRID_SCHEMA,
    TAF_ID,
    TableKind,
    calculate_from_registry,
)
from pmp_toolkit.rainfall.gtsmr_spatial import SelectedGrossDepth, distribute_from_registry
from tests.native_fixtures import NOTCH_WKT, install_fixture, partition

CRS = "EPSG:4283"


@pytest.mark.parametrize("split", [False, True])
def test_gtsmr_verifies_each_distinct_factor_profile_twice(tmp_path: Path, split: bool) -> None:
    root = tmp_path / "installed"
    _, first = install_fixture(tmp_path / "core", root, crs=CRS, grid_ids=(ANNUAL_EPW_ID,) if split else None)
    if split:
        _, second = install_fixture(tmp_path / "spatial", root, crs=CRS, profile="spatial", grid_ids=(DAF_ID, TAF_ID))
        registries = RegistrySet((first, second))
    else:
        registries = RegistrySet((first,))
    identifiers = (ANNUAL_EPW_ID, DAF_ID, TAF_ID)
    expected = tuple(
        native_point_mean(registries.resolve(name), name, GRID_SCHEMA, wkt=NOTCH_WKT, crs=CRS) for name in identifiers
    )
    with patch.object(provider, "verify_installed", wraps=provider.verify_installed) as verify:
        result = calculate_from_registry(registries, TableKind.COASTAL_ANNUAL, 1, wkt=NOTCH_WKT, crs=CRS)
    assert verify.call_count == 1 + 2 * len(registries.packs)  # One table plus entry and exit per group.
    assert result.grid_means == expected
    assert result.preliminary.depths[0].preliminary_rounded_mm == 100


@pytest.mark.parametrize("reverse", [False, True])
def test_one_open_for_parent_and_subareas(tmp_path: Path, reverse: bool) -> None:
    _, registry = install_fixture(tmp_path, tmp_path / "installed", crs=CRS)
    wkt, children = partition(-30.0025)
    if reverse:
        children = children[::-1]
    parent = native_point_mean(registry, TAF_ID, GRID_SCHEMA, wkt=wkt, crs=CRS)
    expected = tuple(
        (key, native_point_mean(registry, TAF_ID, GRID_SCHEMA, wkt=polygon, crs=CRS)) for key, polygon in children
    )
    with (
        patch.object(registry, "verify", wraps=registry.verify) as verify,
        patch.object(rasterio, "open", wraps=rasterio.open) as opened,  # pyright: ignore[reportUnknownMemberType]
    ):
        result = distribute_from_registry(
            RegistrySet((registry,)),
            SelectedGrossDepth(86400, 100, "synthetic"),
            catchment_wkt=wkt,
            subareas=children,
            crs=CRS,
            expected_catchment_taf=parent,
        )
    assert verify.call_count == 2
    assert opened.call_count == 1
    assert result.catchment.native_mean == parent
    assert tuple((key, record.native_mean) for key, record in result.subareas) == expected
    assert result.shared_boundary_centre_excess == 2


def test_sources_read_each_notice_once_and_retain_complete_cli_records(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    index, registry = install_fixture(tmp_path, tmp_path / "installed")
    with (
        patch.object(provider, "verify_installed", wraps=provider.verify_installed) as verify,
        patch.object(provider, "verify_stream", wraps=provider.verify_stream) as checked_payload,
    ):
        assert (
            main(
                [
                    "data",
                    "sources",
                    "--data-root",
                    str(registry.root),
                    "--index",
                    str(index.path),
                    index.sha256,
                    "--allow-synthetic",
                ]
            )
            == 0
        )
    assert verify.call_count == 3  # Registry opening, group entry and group exit.
    assert checked_payload.call_count == 1  # All seven resources share one synthetic source and notice.
    source = registry.source("synthetic.samples")
    notices = {source["notice"]: registry.notice(source["notice"])}
    resources = [
        {
            "reference": asdict(registry.reference(identifier)),
            "metadata": registry.metadata(identifier),
            "sources": {"synthetic.samples": source},
            "notices": notices,
        }
        for identifier in registry.resource_ids()
    ]
    assert len(resources) == 7
    profile = {
        "pack": asdict(registry.pack),
        "distribution": registry.distribution,
        "trusted_index_sha256": index.sha256,
        "resources": resources,
    }
    expected = {"status": "verified", "data_root": str(registry.root), "profiles": [profile]}
    assert capsys.readouterr().out == json.dumps(expected, sort_keys=True, indent=2, allow_nan=False) + "\n"


@pytest.mark.parametrize("operation", ["sources", "polygons"])
def test_changed_unrelated_file_blocks_grouped_result(tmp_path: Path, operation: str) -> None:
    _, registry = install_fixture(tmp_path, tmp_path / "installed", crs=CRS)
    original = registry.verify
    sibling = registry.root / registry.pack.pack_version / registry.pack.profile / registry.metadata(DAF_ID)["path"]

    def change_after_entry() -> None:
        original()
        sibling.write_bytes(b"altered")

    with patch.object(registry, "verify", side_effect=change_after_entry), pytest.raises(PackError):
        if operation == "sources":
            registry.source_records((TAF_ID,))
        else:
            native_polygon_means(registry, TAF_ID, GRID_SCHEMA, wkts=(NOTCH_WKT, NOTCH_WKT), crs=CRS)
    with pytest.raises(PackError):
        registry.source_records((TAF_ID,))
