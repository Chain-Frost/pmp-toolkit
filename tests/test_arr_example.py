"""Independent check of ARR 2019 v4.2 Book 8 §8.2.2, Tables 8.8.2–3, pp. 94–95.

The two lower anchors of Table 8.8.3 differ from the preceding Table 8.8.1.
Use the anchors printed with the target depths and retain the discrepancy.
"""

from math import log, log10

from pmp_toolkit.rainfall.rare import AnnualRainfall, DurationAnchors, PointRainfall, estimate_rainfall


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


def test_crcch_98_9_section_4_4_table_4_1() -> None:
    """Separate the report's displayed coefficients from its full-precision inputs."""
    source = "Siriwardena and Weinmann (1998), CRCCH 98/9, pp. 30–31"
    basis = AnnualRainfall("Sample", 360, "as published", 1 / 2778000, source)
    anchors = DurationAnchors(24, 207.1, 228.8, 810, source, source)
    years = (50000, 100000, 200000, 500000, 1000000, 2000000)
    ratios = (1.0932, 1.1154, 1.1384, 1.1700, 1.1947, 1.2202)
    printed = (379.6, 428.4, 485.3, 576.1, 659.0, 757.0)
    results = estimate_rainfall(basis, (anchors,), tuple(1 / y for y in years))
    for y, ratio, depth, result in zip(years, ratios, printed, results, strict=True):
        # Display precision checks only. Do not feed rounded fit parameters to production.
        u = log10(y / 2000) / 3.1427
        assert abs(1 + 0.1911 * u + 0.0415 * u**2 - ratio) <= 0.00005
        assert 228.8 ** (ratio - 0.00005) <= depth <= 228.8 ** (ratio + 0.00005)
        # Independent base-10 calculation directly from the three depths.
        x = log10(y / 2000)
        span = log10(2778000 / 2000)
        slope = log10(228.8 / 207.1) / log10(2)
        gap = log10(810 / 228.8) / span
        expected = 228.8 * 10 ** (x * (slope + (gap - slope) * x / span))
        assert result.depth_mm is not None and abs(result.depth_mm - expected) <= 1e-9
        assert abs(result.depth_mm - depth) > 0.05  # Retain the direct residual.


def _example_arfs(hours: int, years: int) -> tuple[float, float]:
    """Forensic check only for the 439 km² example. Both equations use fractional AEP."""
    area = 439
    minutes = hours * 60
    f = 0.3 + log10(1 / years)
    if hours == 12:
        # Book 2 Eq 2.4.1 and Book 8 Eq 8.8.2.
        current = (
            1
            - 0.287 * (area**0.265 - 0.439 * log10(minutes)) * minutes**-0.36
            + 0.00226 * area**0.226 * minutes**0.125 * f
            + 0.0141 * area**0.213 * 10 ** (-0.021 * (minutes - 180) ** 2 / 1440) * f
        )
        old = 1 - 0.1 * (area**0.14 - 0.879) - 0.029 * area**0.233 * (1.255 - log10(hours))
    else:
        # Book 2 Eq 2.4.2 Southern Temperate and historical Victorian long duration.
        current = (
            1
            - 0.158 * (area**0.276 - 0.372 * log10(minutes)) * minutes**-0.315
            + 0.000141 * area**0.41 * minutes**0.15 * f
            + 0.01 * 10 ** (-0.0027 * area * minutes / 1440) * f
        )
        old = 1 - 0.4 * (area**0.14 - 0.7 * log10(hours)) * hours**-0.48 + 0.0002 * area**0.4 * hours**0.41 * f
    return current, old


def test_arr_arf_versions_and_mixed_endpoint_failure() -> None:
    """Explain both sets of lower anchors without using a mixed curve in the API."""
    source = "ARR Book 8 §8.2"
    basis = AnnualRainfall("Example", 439, "as published", 1 / 2280000, source)
    rows = (
        (12, 111.4 * 1.513, 111.4 * 1.698, 510, (142.3, 158.5), (140.3, 157.5), (1.050, 1.102, 1.125, 1.179)),
        (24, 222.1, 246.4, 630, (203.8, 225.7), (190.4, 210.7), (1.044, 1.087, 1.106, 1.149)),
        (48, 298.7, 332.0, 810, (278.5, 308.9), (268.0, 296.7), (1.041, 1.081, 1.097, 1.135)),
    )
    years = (10000, 50000, 100000, 500000, 2280000)
    for hours, p, q, pmp, modern, legacy, ratios in rows:
        first, old_first = _example_arfs(hours, 1000)
        second, old_second = _example_arfs(hours, 2000)
        assert abs(p * first - modern[0]) <= 0.05 and abs(q * second - modern[1]) <= 0.05
        assert abs(p * old_first - legacy[0]) <= 0.05 and abs(q * old_second - legacy[1]) <= 0.05
        point = PointRainfall(p, q, first, second, "Book 2 §4.3")
        row = DurationAnchors.from_point(hours, point, pmp, source, source)
        results = estimate_rainfall(basis, (row,), tuple(1 / y for y in years))
        for y, result in zip(years, results, strict=True):
            expected = _reference_depth(p * first, q * second, pmp, y)
            assert result.depth_mm is not None and abs(result.depth_mm - expected) <= 1e-9
        for result, ratio in zip(results[:-1], ratios, strict=True):
            assert result.depth_mm is not None
            assert abs(log(result.depth_mm) / log(q * second) - ratio) <= 0.0005
        assert results[-1].depth_mm == pmp
        assert (q * old_second) ** (log(pmp) / log(q * second)) < pmp - 1
