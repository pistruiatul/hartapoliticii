from scrapers.news.extractor import extract_candidate_names, extract_qualifiers


def test_extract_candidates_and_read_also_cutoff():
    text = (
        "Președintele Kelemen Hunor și Alexandru Nazare, ministrul finanțelor, "
        "au discutat luni la București cu Titus Corlățean. "
        "Citește și: Emil Boc a vizitat Cluj."
    )
    names = extract_candidate_names(text)
    assert "Kelemen Hunor" in names
    assert "Alexandru Nazare" in names
    assert "Titus Corlățean" in names
    # Anything after "Citește și" must be ignored.
    assert "Emil Boc" not in names


def test_extract_qualifiers_filters_verbs_and_keeps_roles():
    text = (
        "Alexandru Nazare, ministrul finanțelor, a spus că bugetul e gata. "
        "Kelemen Hunor, a declarat că va susține legea. "
        "Titus Corlățean, fost ministru de externe, a participat."
    )
    names = ["Alexandru Nazare", "Kelemen Hunor", "Titus Corlățean"]
    qualifiers = extract_qualifiers(text, names)
    assert ("Alexandru Nazare", "ministrul finanțelor") in qualifiers
    assert ("Titus Corlățean", "fost ministru de externe") in qualifiers
    assert all(name != "Kelemen Hunor" for name, _ in qualifiers)
