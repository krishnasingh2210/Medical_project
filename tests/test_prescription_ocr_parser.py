from services.prescription_ocr_service import parse_prescription_text


def test_parser_recovers_contextual_dextrose_and_ors_ocr_typos():
    raw_text = """
    Hu 10 Sh detroy. Cy phat
    Moots Fluid todake
    =A
    RS
    > grhoks.
    """

    medicines = parse_prescription_text(raw_text)["medicines"]
    by_name = {item["medicine_name"]: item for item in medicines}

    dextrose = by_name["Possible Dextrose IV infusion"]
    assert dextrose["is_uncertain"] is True
    assert dextrose["is_confirmed"] is False
    assert dextrose["frequency"] == ""
    assert dextrose["morning"] is False

    ors = by_name["ORS (Oral Rehydration Salts)"]
    assert ors["is_uncertain"] is True
    assert ors["is_confirmed"] is False
    assert ors["dosage"] == ""
    assert ors["frequency"] == ""


def test_parser_does_not_infer_ors_from_an_isolated_ocr_fragment():
    medicines = parse_prescription_text(
        "A routine report says OR 2 is a code, and RS is a separate entry."
    )["medicines"]

    assert medicines == []
