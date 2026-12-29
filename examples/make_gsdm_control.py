"""Write the invented GDA94 polygon from the historical GSDM release control."""

import json
from argparse import ArgumentParser
from pathlib import Path


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New GeoJSON file")
    args = parser.parse_args()

    west, south, east, north = 120.1017, -26.2023, 120.2983, -26.0017
    corners = [(west, south), (east, south), (east, north), (west, north), (west, south)]
    ring = [
        (x1 + (x2 - x1) * i / 50, y1 + (y2 - y1) * i / 50)
        for (x1, y1), (x2, y2) in zip(corners, corners[1:], strict=False)
        for i in range(50)
    ] + [corners[0]]
    polygon = {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": "EPSG:4283"}},
        "features": [{"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [ring]}}],
    }
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(polygon, stream)


if __name__ == "__main__":
    main()
