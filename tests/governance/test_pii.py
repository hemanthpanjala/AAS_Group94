from governance.pii import mask_structure, mask_text, scan


def types(text):
    return [f.type for f in scan(text)]


def test_aadhaar_with_spaces_is_masked_to_last_four():
    out, found = mask_text("id 2345 6789 0123 on file")
    assert out == "id XXXX XXXX 0123 on file"
    assert [f.type for f in found] == ["AADHAAR"]


def test_pan_is_masked():
    out, _ = mask_text("PAN ABCDE1234F here")
    assert "ABCDE1234F" not in out and "XXXXX****F" in out


def test_email_is_masked():
    out, _ = mask_text("mail ravi.k@example.com now")
    assert "ravi.k@example.com" not in out and "r***@example.com" in out


def test_indian_mobile_formats():
    for number in ["98765 43210", "9876543210", "+91 98765 43210", "+919876543210", "91234-56780"]:
        assert types(f"call {number} today") == ["PHONE"], number


def test_phone_is_not_taken_for_aadhaar_and_the_other_way_round():
    assert types("+919876543210") == ["PHONE"]
    assert types("2345 6789 0123") == ["AADHAAR"]


def test_ordinary_numbers_are_left_alone():
    for text in ["2026-12-10", "3 years", "ratings 4 and 5", "50,000 invoices", "Spring Boot 2.x", "v3"]:
        assert scan(text) == [], text


def test_masking_twice_changes_nothing():
    once, _ = mask_text("a@b.com 98765 43210 ABCDE1234F 2345 6789 0123")
    twice, found = mask_text(once)
    assert once == twice and found == []


def test_findings_never_hold_the_raw_value():
    _, found = mask_structure({"n": "ring 98765 43210"})
    assert found == [{"path": "$.n", "type": "PHONE"}]


def test_system_keys_are_not_scanned():
    digits_hash = "123456789012"           # looks like an Aadhaar number by chance
    out, found = mask_structure({"provenance": [{"sha256": digits_hash}], "note": "ok"},
                                skip_keys=("provenance",))
    assert out["provenance"][0]["sha256"] == digits_hash and found == []


def test_nested_structures_are_masked_with_paths():
    obj = {"a": [{"b": "x 98765 43210"}], "c": {"d": "ABCDE1234F"}}
    out, found = mask_structure(obj)
    assert "98765" not in str(out) and "ABCDE" not in str(out)
    assert {f["path"] for f in found} == {"$.a[0].b", "$.c.d"}
