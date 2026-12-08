from easysearch.query.normalize import (
    cyrillic_to_latin, latin_to_cyrillic, normalize_text, query_variants, tokenize,
)
from easysearch.query.text import normalize_tokens, remove_stopwords, stem_token


def test_apostrophe_and_unicode_normalization():
    assert normalize_text("O‘ZBEK   GʻALABA") == "o'zbek g'alaba"


def test_uzbek_latin_to_cyrillic_digraphs():
    assert latin_to_cyrillic("shahar chiroyli o'zbek g'isht") == "шаҳар чиройли ўзбек ғишт"


def test_cyrillic_to_latin_uzbek():
    assert cyrillic_to_latin("Ўзбекистон ғалаба шаҳар") == "o'zbekiston g'alaba shahar"


def test_query_variants_include_both_scripts():
    variants = query_variants("O'zbekiston yangiliklari")
    assert "o'zbekiston yangiliklari" in variants
    assert "ўзбекистон янгиликлари" in variants


def test_tokenizer_keeps_uzbek_apostrophe_word():
    assert tokenize("O'zbekiston, Toshkent! 2026") == ["o'zbekiston", "toshkent", "2026"]


def test_stopwords_for_language_variants():
    assert remove_stopwords(["va", "yangilik", "bu"], "uz-Latn") == ["yangilik"]
    assert remove_stopwords(["и", "новости"], "ru") == ["новости"]
    assert remove_stopwords(["the", "search"], "en") == ["search"]


def test_conservative_stemming():
    assert stem_token("kitoblar", "uz") == "kitob"
    assert stem_token("работами", "ru") == "работ"
    assert stem_token("searching", "en") == "search"


def test_normalize_tokens_pipeline():
    assert normalize_tokens("Bu kitoblar va yangiliklar", "uz-Latn") == [
        "kitob", "yangilik"
    ]


def test_uzbek_yo_digraph_round_trip():
    assert latin_to_cyrillic("daryo") == "дарё"
    assert "daryo" in query_variants("дарё")


def test_uzbek_word_initial_ye():
    assert latin_to_cyrillic("Yevropa") == "европа"
    assert cyrillic_to_latin("Европа") == "yevropa"


def test_synonym_variants_are_deterministic_and_keep_original():
    from easysearch.query.normalize import synonym_variants

    variants = synonym_variants("yangi avtomobil")
    assert variants[0] == "yangi avtomobil"
    assert "yangi mashina" in variants
    assert "yangi avto" in variants


def test_synonym_expansion_is_not_applied_to_unknown_terms():
    from easysearch.query.normalize import synonym_variants

    assert synonym_variants("qwerty") == ("qwerty",)


def test_uzbek_suffix_stemming():
    assert stem_token("kitoblar", "uz") == "kitob"
    assert stem_token("mashinalar", "uz") == "mashina"
