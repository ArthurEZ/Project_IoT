from pipeline import matches_owner


def test_match_ignores_case_and_spacing():
    assert matches_owner("TO: Som chai K.\nBangkok", ["SOMCHAI"])


def test_thai_name_matches():
    assert matches_owner("ผู้รับ สมชาย ใจดี", ["สมชาย"])


def test_other_recipient_does_not_match():
    assert not matches_owner("TO: WICHAI J.", ["SOMCHAI", "สมชาย"])


def test_blank_keywords_never_match_everything():
    assert not matches_owner("anything", [" ", ""])
