"""Offline reuse of the published annual Coastal A candidate envelope, with invented lower anchors."""

from math import isclose

from pmp_toolkit.rainfall.rare import AnnualRainfall, DurationAnchors, estimate_rainfall


def test_offline_annual_coastal_candidate() -> None:
    # Installed acceptance, Toolkit 18148f4, envelope SHA-256
    # 312c1a553c4f781202fd7e79aeb8bcc5553e0a78809e5c0f3c5a6d9d752b55a0.
    # Use the reported area precision. The 24 h and 48 h candidates have no adopted stage.
    source = "https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7277336817"
    basis = AnnualRainfall("Coastal A", 1429.877396, "Historical annual")
    lower = "Synthetic areal controls, 25% and 30% of each candidate, for software verification only"
    rows = (
        DurationAnchors(24, 240, 288, 960, lower, source),
        DurationAnchors(48, 322.5, 387, 1290, lower, source),
    )
    targets = (1 / 2000, 1e-4, 1e-5, 1e-6)
    results = estimate_rainfall(basis, rows, targets)
    assert len(results) == 8
    # Independent trapezoidal integral of the linearly varying log-depth slope against log(1/AEP).
    # At the stated area, endpoint slopes are 0.263034405833794 and 0.148086925052209.
    # Tolerance covers binary64 evaluation only. It says nothing about site accuracy.
    expected = ((288, 428.752586972668, 693.521909999589), (387, 576.136288744523, 931.920066561947))
    for i, anchors in enumerate(rows):
        group = results[i * len(targets) : (i + 1) * len(targets)]
        assert tuple(item.aep for item in group) == targets
        assert all(item.anchors == anchors for item in group)
        for item, depth in zip(group[:-1], expected[i], strict=True):
            assert item.blocked_reason is None
            assert item.depth_mm is not None and isclose(item.depth_mm, depth, rel_tol=0, abs_tol=1e-9)
        # 1 in a million lies beyond the annual PMP for this area. Keep the refusal in each group.
        assert group[-1].depth_mm is None
        assert group[-1].blocked_reason
