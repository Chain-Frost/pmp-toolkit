"""Independent check of ARR 2019 v4.2 Book 8 §8.2.2, Tables 8.8.2–3, pp. 94–95.

The two lower anchors of Table 8.8.3 differ from the preceding Table 8.8.1.
Use the anchors printed with the target depths and retain the discrepancy.
"""

from math import log

from pmp_toolkit.rainfall.rare import AnnualRainfall, DurationAnchors, estimate_rainfall


def _reference_depth(first: float, second: float, pmp: float, years: int) -> float:
    """Evaluate the unique quadratic in log space via its three basis weights."""
    fraction = log(years / 2000) / log(2280000 / 2000)
    slope_weight = (1 - fraction) * log(years / 2000) / log(2)
    return second * (pmp / second) ** (fraction**2) * (second / first) ** slope_weight


def test_arr_book_8_table_8_8_3() -> None:
    source = "ARR 2019 Book 8 v4.2 Table 8.8.3"
    basis = AnnualRainfall("ARR worked example", 439.0, "as published", 1 / 2280000, source)
    data = (
        (12, 140.3, 157.5, 510.0, (203.1, 263.8, 296.0, 388.7)),
        (24, 190.4, 210.7, 630.0, (266.1, 335.7, 370.9, 467.3)),
        (48, 268.0, 296.7, 810.0, (375.2, 470.0, 516.4, 638.2)),
    )
    durations = tuple(DurationAnchors(hours, a, b, pmp, source, source) for hours, a, b, pmp, _ in data)
    years = (10000, 50000, 100000, 500000)
    results = estimate_rainfall(basis, durations, tuple(1 / y for y in years))
    assert len(results) == len(years) * len(data)
    within_print_precision: list[tuple[int, int]] = []
    for index, (hours, a, b, pmp, published) in enumerate(data):
        for offset, (y, printed) in enumerate(zip(years, published, strict=True)):
            result = results[index * len(years) + offset]
            assert result.anchors == durations[index]
            assert result.aep == 1 / y
            assert result.blocked_reason is None
            assert result.depth_mm is not None
            assert abs(result.depth_mm - _reference_depth(a, b, pmp, y)) <= 1e-9
            # Half a last printed digit on both lower depths and the output.
            # Hold the stipulated PMP and its probability fixed. The first
            # anchor has negative weight, the second positive throughout.
            low = _reference_depth(a + 0.05, b - 0.05, pmp, y)
            high = _reference_depth(a - 0.05, b + 0.05, pmp, y)
            if low - 0.05 <= printed <= high + 0.05:
                within_print_precision.append((hours, y))
    # A regression record of the mismatch, not qualification against ARR.
    assert within_print_precision == [(48, 10000)]


def test_siriwardena_weinmann_appendix_b() -> None:
    """Check the original method's separate example to half the printed millimetre."""
    source = "Siriwardena and Weinmann (1998), CRCCH Report 98/9, Appendix B, Table B3, p. 49"
    basis = AnnualRainfall("CRCCH worked example", 2000.0, "as published", 1 / 500000, source)
    durations = (
        DurationAnchors(24, 173.2, 192.0, 700.0, source, source),
        DurationAnchors(48, 206.2, 228.3, 930.0, source, source),
    )
    years = (5000, 10000, 20000, 50000, 100000, 200000)
    printed = ((223, 254, 294, 364, 435, 529), (265, 304, 355, 448, 546, 679))
    results = estimate_rainfall(basis, durations, tuple(1 / y for y in years))
    assert len(results) == len(years) * len(durations)
    for index, row in enumerate(printed):
        for offset, (y, depth) in enumerate(zip(years, row, strict=True)):
            result = results[index * len(years) + offset]
            assert result.anchors == durations[index]
            assert result.aep == 1 / y
            assert result.blocked_reason is None
            assert result.depth_mm is not None
            assert abs(result.depth_mm - depth) <= 0.5
