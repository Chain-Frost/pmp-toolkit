"""Build synthetic GSDM geometry, depths and a pinned DDA table."""

import pytest
from shapely.geometry import box

from pmp_toolkit.core.models import RawDepth
from pmp_toolkit.data.contract import TrustedIndex, file_digest
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.registry import Registry
from pmp_toolkit.gis.catchments import (
    ResolvedCatchment,
    resolve_geometry,
)
from pmp_toolkit.methods.gsdm.dda import LoadedDda, load_dda
from pmp_toolkit.methods.gsdm.engine import Elevation, GsdmInput, Moisture
from pmp_toolkit.methods.gsdm.spatial import (
    Placement,
    SpatialTemplate,
    Table2Depths,
    Table2Row,
    TemplateEllipse,
)
from scripts.synthetic_pack import make_pack, stage_synthetic_gsdm

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false

PLACEMENT = Placement(0, -3_000_000, 0, "synthetic anchor")
TEMPLATE = SpatialTemplate(
    (
        TemplateEllipse("inner", box(-500, -500, 500, 500), 1),
        TemplateEllipse("middle", box(-1000, -1000, 1000, 1000), 4),
        TemplateEllipse("outer", box(-2000, -2000, 2000, 2000), 16),
    ),
    "invented square contours, not the GSDM figure",
)
TABLE = Table2Depths(
    3600,
    (Table2Row("inner", (RawDepth("combined", 300),)),),
    "invented full-contour depth",
)


def parent_box() -> ResolvedCatchment:
    return resolve_geometry(box(-1500, -3_000_750, 1500, -2_999_250), "EPSG:9473")


@pytest.fixture(scope="module")
def dda(tmp_path_factory: pytest.TempPathFactory) -> LoadedDda:
    # The decoded table and resource reference are immutable.
    tmp_path = tmp_path_factory.mktemp("gsdm-dda")
    staged = tmp_path / "staged"
    stage_synthetic_gsdm(staged, "0.1.0-synthetic.1")
    index, bundle = make_pack(staged, tmp_path)
    trusted = TrustedIndex(index, file_digest(index)["sha256"])
    root = tmp_path / "installed"
    install_pack(trusted, bundle, root)
    return load_dda(Registry(root, trusted, allow_synthetic=True))


def estimate_input(parent: ResolvedCatchment) -> GsdmInput:
    return GsdmInput(
        parent.area_km2,
        3600,
        21600,
        "synthetic area",
        "synthetic duration",
        Moisture(0.8, "synthetic MAF"),
        Elevation(1, "synthetic EAF"),
    )
