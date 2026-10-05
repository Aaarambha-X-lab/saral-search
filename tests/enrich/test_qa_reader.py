from csearch.enrich.qa_reader import ExtractiveQAReader


def test_qa_reader_detects_question_intent():
    reader = ExtractiveQAReader()

    # True questions
    assert reader.is_question_intent("how to assemble vacuum?") is True
    assert reader.is_question_intent("does this filter fit v11") is True
    assert reader.is_question_intent("is it waterproof") is True
    assert reader.is_question_intent("what is the warranty period") is True
    assert reader.is_question_intent("compatible with iphone 15?") is True

    # Standard keyword searches should return False
    assert reader.is_question_intent("nike running shoes") is False
    assert reader.is_question_intent("blue dress") is False
    assert reader.is_question_intent("iphone case") is False
    assert reader.is_question_intent("short") is False


def test_qa_reader_extracts_precise_answer_substring():
    reader = ExtractiveQAReader()
    doc_text = (
        "Lightweight cordless vacuum. "
        "This quick-release replacement battery is 100% compatible with Dyson V11 and V15 series. "
        "It provides up to 60 minutes of fade-free suction power. "
        "Charging time is approximately 4.5 hours."
    )

    query = "does this battery fit dyson v11?"
    snippet = reader.extract_snippet(
        query=query,
        candidate_doc_id="acme!US!bat_100",
        document_text=doc_text,
    )

    assert snippet is not None
    assert snippet.source_doc_id == "acme!US!bat_100"
    # Zero Hallucination: Strict verified substring
    assert snippet.answer in doc_text
    assert "compatible with Dyson V11" in snippet.answer
    assert snippet.confidence >= 0.5


def test_qa_reader_ignores_non_question_queries():
    reader = ExtractiveQAReader()
    doc_text = "Men athletic shoes running walking sneaker."

    # Standard keyword query must not trigger snippet extraction (zero overhead)
    assert reader.extract_snippet("running shoes", "doc_1", doc_text) is None
