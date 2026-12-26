"""Public BoM rule types and the independent qualification decoder."""

import pytest

from pmp_toolkit.gis import bom_rules, qualification, regions


def test_existing_rule_imports_retain_type_identity() -> None:
    assert bom_rules.ZoneRole is qualification.ZoneRole
    assert bom_rules.DurationBand is qualification.DurationBand
    assert bom_rules.FeatureBinding is qualification.FeatureBinding
    assert bom_rules.FaceControl is qualification.FaceControl
    assert bom_rules.ExternalDomain is qualification.ExternalDomain
    assert bom_rules.Qualification is qualification.Qualification
    assert bom_rules.IntermediateFace is regions.IntermediateFace
    assert bom_rules.GsdmDurationConstraint is regions.GsdmDurationConstraint


@pytest.mark.parametrize("document", [None, [], {"schema_version": 1}, {"unreviewed": True}])
def test_qualification_decoder_rejects_incomplete_or_unknown_documents(document: object) -> None:
    with pytest.raises(ValueError, match="qualification"):
        qualification.decode_qualification(document)
