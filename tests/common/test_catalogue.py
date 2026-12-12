import copy

from common.catalogue import Catalogue


def contents_from(pipeline_inputs):
    return {sid: {"obj": copy.deepcopy(obj)} for sid, obj in pipeline_inputs.items()}


def base_inputs():
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parents[2] / "data" / "synthetic" / "catalogue"
    return {f"catalogue/{n}.json": json.loads((root / f"{n}.json").read_text(encoding="utf-8"))
            for n in ("jds", "rubrics", "modules")}


def test_clean_catalogue_has_no_issues():
    c = Catalogue.from_contents(contents_from(base_inputs()))
    assert c.issues == [] and len(c.modules) == 10


def test_current_versions_are_found():
    c = Catalogue.from_contents(contents_from(base_inputs()))
    assert c.jd_current_version("JD-BE-02") == 3 and c.jd_current_version("JD-BE-03") == 2
    assert c.rubric_current_version("RB-BACKEND") == 3
    assert c.jd_current_version("NOPE") is None


def test_prerequisite_loop_is_rejected():
    data = base_inputs()
    mods = {m["module_id"]: m for m in data["catalogue/modules.json"]}
    mods["M-JAVA-ADV"]["prerequisites"] = ["M-SPRING-DEEP"]        # Java needs Spring, Spring needs Java
    c = Catalogue.from_contents(contents_from(data))
    assert "M-JAVA-ADV" not in c.modules and "M-SPRING-DEEP" not in c.modules
    assert {i["item"] for i in c.issues if i["code"] == "Q011"} >= {"M-JAVA-ADV", "M-SPRING-DEEP"}


def test_dangling_prerequisite_is_rejected():
    data = base_inputs()
    data["catalogue/modules.json"][1]["prerequisites"] = ["M-DOES-NOT-EXIST"]
    c = Catalogue.from_contents(contents_from(data))
    assert "M-SPRING-DEEP" not in c.modules
    assert any(i["code"] == "Q011" and i["item"] == "M-SPRING-DEEP" for i in c.issues)


def test_module_with_unknown_rubric_is_rejected():
    data = base_inputs()
    data["catalogue/modules.json"][0]["rubric_id"] = "RB-NOPE"
    c = Catalogue.from_contents(contents_from(data))
    assert "M-JAVA-ADV" not in c.modules


def test_rubric_weights_must_add_up_to_one():
    data = base_inputs()
    data["catalogue/rubrics.json"][1]["criteria"][0]["weight"] = 0.9
    c = Catalogue.from_contents(contents_from(data))
    assert ("RB-BACKEND", 3) not in c.rubrics
    assert any(i["kind"] == "rubric" and i["code"] == "Q001" for i in c.issues)


def test_missing_catalogue_file_is_reported():
    data = base_inputs()
    del data["catalogue/rubrics.json"]
    c = Catalogue.from_contents(contents_from(data))
    assert any(i["code"] == "Q011" and i["item"] == "catalogue/rubrics.json" for i in c.issues)


def test_modules_that_need_a_rejected_module_are_rejected_too():
    data = base_inputs()
    mods = {m["module_id"]: m for m in data["catalogue/modules.json"]}
    mods["M-JAVA-ADV"]["prerequisites"] = ["M-SPRING-DEEP"]        # loop: Java <-> Spring
    c = Catalogue.from_contents(contents_from(data))
    # System design needs Spring, which was dropped with the loop, so it cannot stay
    assert "M-SYSDESIGN" not in c.modules
    for m in c.modules.values():
        assert all(p in c.modules for p in m["prerequisites"])


def test_cascade_does_not_depend_on_file_order():
    data = base_inputs()
    data["catalogue/modules.json"].reverse()                         # dependants now come first
    mods = {m["module_id"]: m for m in data["catalogue/modules.json"]}
    mods["M-KAFKA-101"]["rubric_id"] = "RB-NOPE"
    c = Catalogue.from_contents(contents_from(data))
    assert not {"M-KAFKA-101", "M-KAFKA-ADV", "M-SYSDESIGN"} & set(c.modules)
    assert next(i for i in c.issues if i["item"] == "M-KAFKA-101")["field"] == "rubric_id"
