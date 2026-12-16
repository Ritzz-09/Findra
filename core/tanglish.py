"""Lightweight Tanglish (phonetic Tamil in Latin script) query expansion helper."""

from __future__ import annotations

import re

# Common Tanglish words & phrases -> Tamil script
TANGLISH_PHRASES: dict[str, str] = {
    "min thadai": "மின்தடை",
    "anna nagar": "அண்ணா நகர்",
    "iratha alutham": "இரத்த அழுத்தம்",
    "sarkarai alavu": "சர்க்கரை அளவு",
    "masala thosai": "மசாலா தோசை",
    "masala dosa": "மசாலா தோசை",
}

TANGLISH_WORDS: dict[str, str] = {
    "minthadai": "மின்தடை",
    "arivippu": "அறிவிப்பு",
    "madurai": "மதுரை",
    "chennai": "சென்னை",
    "adyar": "அடையாறு",
    "adaiyaru": "அடையாறு",
    "maruthuva": "மருத்துவ",
    "maruthuvam": "மருத்துவம்",
    "noolagam": "நூலகம்",
    "rayil": "ரயில்",
    "payanam": "பயணம்",
    "thosai": "தோசை",
    "dosa": "தோசை",
    "puthagam": "புத்தகம்",
    "tamil": "தமிழ்",
    "thamizh": "தமிழ்",
    "kaalai": "காலை",
    "maalai": "மாலை",
    "iravu": "இரவு",
    "panam": "பணம்",
    "veedu": "வீடு",
    "velai": "வேலை",
    "unavu": "உணவு",
    "thanni": "தண்ணீர்",
    "marunthu": "மருந்து",
    "seithi": "செய்தி",
}

_CONSONANTS: list[tuple[str, str]] = [
    ("nth", "ந்த"),
    ("ndh", "ந்த"),
    ("ng", "ங்க"),
    ("nj", "ஞ்ச"),
    ("th", "த"),
    ("dh", "த"),
    ("sh", "ஷ"),
    ("zh", "ழ"),
    ("ch", "ச"),
    ("kh", "க"),
    ("gh", "க"),
    ("ph", "ப"),
    ("bh", "ப"),
    ("k", "க"),
    ("g", "க"),
    ("c", "ச"),
    ("s", "ச"),
    ("j", "ஜ"),
    ("t", "ட"),
    ("d", "ட"),
    ("n", "ந"),
    ("p", "ப"),
    ("b", "ப"),
    ("m", "ம"),
    ("y", "ய"),
    ("r", "ர"),
    ("l", "ல"),
    ("v", "வ"),
    ("w", "வ"),
    ("z", "ழ"),
    ("h", "ஹ"),
]

_VOWEL_SIGNS: list[tuple[str, str]] = [
    ("aa", "ா"),
    ("ai", "ை"),
    ("au", "ௌ"),
    ("ee", "ீ"),
    ("ii", "ீ"),
    ("oo", "ூ"),
    ("uu", "ூ"),
    ("a", ""),
    ("i", "ி"),
    ("u", "ு"),
    ("e", "ெ"),
    ("o", "ொ"),
]

_INDEP_VOWELS: list[tuple[str, str]] = [
    ("aa", "ஆ"),
    ("ai", "ஐ"),
    ("au", "ஔ"),
    ("ee", "ஈ"),
    ("ii", "ஈ"),
    ("oo", "ஊ"),
    ("uu", "ஊ"),
    ("a", "அ"),
    ("i", "இ"),
    ("u", "உ"),
    ("e", "எ"),
    ("o", "ஒ"),
]

_ASCII_WORD_RE = re.compile(r"^[a-zA-Z]{3,}$")


def tanglish_word_to_tamil(word: str) -> str:
    """Best-effort phonetic transliteration of a Tanglish word to Tamil script."""
    w = word.lower().strip()
    if w in TANGLISH_WORDS:
        return TANGLISH_WORDS[w]

    out: list[str] = []
    i = 0
    n = len(w)
    while i < n:
        matched_cons = None
        for pat, tam in _CONSONANTS:
            if w.startswith(pat, i):
                matched_cons = (pat, tam)
                break

        if matched_cons:
            pat, tam = matched_cons
            i += len(pat)
            matched_v = None
            for v_pat, v_sign in _VOWEL_SIGNS:
                if w.startswith(v_pat, i):
                    matched_v = (v_pat, v_sign)
                    break
            if matched_v:
                v_pat, v_sign = matched_v
                i += len(v_pat)
                out.append(tam + v_sign)
            else:
                out.append(tam + "்")
            continue

        matched_indep = None
        for v_pat, v_char in _INDEP_VOWELS:
            if w.startswith(v_pat, i):
                matched_indep = (v_pat, v_char)
                break
        if matched_indep:
            v_pat, v_char = matched_indep
            i += len(v_pat)
            out.append(v_char)
            continue

        i += 1

    return "".join(out)


def expand_tanglish_query(query: str) -> list[str]:
    """Return Tamil script candidate terms for any Tanglish phrases/words in query."""
    q_lower = query.lower()
    candidates: list[str] = []

    for phrase, tam in TANGLISH_PHRASES.items():
        if phrase in q_lower and tam not in candidates:
            candidates.append(tam)

    for tok in re.findall(r"[a-zA-Z]+", q_lower):
        if tok in TANGLISH_WORDS:
            tam = TANGLISH_WORDS[tok]
            if tam not in candidates:
                candidates.append(tam)
        elif _ASCII_WORD_RE.match(tok):
            # Only add phonetic fallback if it looks plausibly Tanglish (contains Tamil-style clusters/endings)
            if tok.endswith("ai") or any(
                hint in tok
                for hint in ("th", "zh", "ng", "nd", "aa", "oo", "ee", "agam", "ippu")
            ):
                tam = tanglish_word_to_tamil(tok)
                if tam and tam not in candidates:
                    candidates.append(tam)

    return candidates
