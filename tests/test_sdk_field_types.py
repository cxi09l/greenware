"""The field guide distinguishes counts from collections before a build."""
import greenware as gw


def test_build_field_types():
    fields = gw.build.result_fields()["BuildResult"]
    assert fields["parts"] == "int"
    assert fields["pictures"] == "list[str]"
