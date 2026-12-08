"""Language-aware stopword filtering and conservative suffix stemming."""
from __future__ import annotations

from easysearch.query.normalize import normalize_text, tokenize

STOPWORDS: dict[str, frozenset[str]] = {
    "uz": frozenset("""
        va yoki ammo lekin bilan uchun haqida kabi ham bu shu u ular men sen
        biz siz nima qanday qayer qachon nega kimdan uning mening juda emas
        edi ekan bor yo'q yoq kerak mumkin
    """.split()),
    "ru": frozenset("""
        и или но а в во на к ко с со у о об от до из для по при над под
        это эта этот эти тот та те он она оно они мы вы я ты их его ее
        как что где когда почему кто не ни да нет был была были быть есть
    """.split()),
    "en": frozenset("""
        a an the and or but if then else of at by for with about against
        between into through during before after above below to from up down
        in out on off over under again further once here there when where why
        how all any both each few more most other some such no nor not only
        own same so than too very can will just should now is are was were be
        been being have has had do does did i me my we our you your he she it
        they them their this that these those
    """.split()),
}

# Conservative suffixes: only remove when a meaningful stem remains.
_SUFFIXES = {
    "uz": ("laringiz", "larimiz", "laring", "lari", "lar", "ning", "dagi", "dan",
           "gacha", "lik", "chi", "ni", "ga", "ka", "ta", "da", "de"),
    "ru": ("иями", "ями", "ами", "ого", "ему", "ому", "ыми", "ими",
           "ать", "ять", "ить", "ться", "ами", "ах", "ях", "ов",
           "ев", "ом", "ем", "ам", "ям", "ы", "и", "а", "я", "е"),
    "en": ("ization", "ational", "fulness", "ousness", "iveness",
           "ments", "ment", "ness", "ingly", "edly", "ing", "ed",
           "ies", "es", "s"),
}


def remove_stopwords(tokens: list[str], language: str) -> list[str]:
    """Remove known stopwords; accepts uz-Latn/uz-Cyrl language labels."""
    key = "uz" if language.startswith("uz") else language
    stop = STOPWORDS.get(key, frozenset())
    return [token for token in tokens if token not in stop]


def stem_token(token: str, language: str) -> str:
    """Apply a small, conservative suffix rule set (not a linguistic model)."""
    key = "uz" if language.startswith("uz") else language
    suffixes = _SUFFIXES.get(key, ())
    for suffix in sorted(suffixes, key=len, reverse=True):
        minimum = 3 if key == "en" else 2
        if token.endswith(suffix) and len(token) - len(suffix) >= minimum:
            return token[:-len(suffix)]
    return token


def normalize_tokens(value: str, language: str = "uz-Latn",
                     drop_stopwords: bool = True, stem: bool = True) -> list[str]:
    """Tokenize, optionally remove stopwords, and stem in a stable order."""
    tokens = tokenize(value)
    if drop_stopwords:
        tokens = remove_stopwords(tokens, language)
    if stem:
        tokens = [stem_token(token, language) for token in tokens]
    return tokens
