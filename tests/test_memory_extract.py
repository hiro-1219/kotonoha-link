from kotonoha_link.memory.extract import (
    extract_entities,
    extract_gists,
    extract_keywords,
    normalize_content,
)


def test_extract_keywords_japanese():
    keywords = extract_keywords("Pythonで音声認識を使っています")
    assert "python" in keywords
    assert "音声認識" in keywords


def test_extract_entities_katakana_and_quoted():
    entities = extract_entities("琴葉茜の声で「テスト」します KotonohaLink")
    assert "琴葉茜" in entities
    assert "テスト" in entities
    assert "KotonohaLink" in entities


def test_extract_gists_preference():
    gists = extract_gists("コーヒーが好きです")
    assert len(gists) == 1
    assert gists[0].category == "preference"
    assert "コーヒー" in gists[0].content


def test_extract_gists_name():
    gists = extract_gists("名前は太郎です")
    assert any(g.category == "person" for g in gists)
    assert any("太郎" in g.content for g in gists)


def test_normalize_content():
    assert normalize_content("  テスト　") == "テスト"
