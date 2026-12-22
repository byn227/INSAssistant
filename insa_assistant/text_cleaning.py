"""Nettoyage du texte extrait des documents.

- normalize_text / normalize_source : normalisation à la conversion (prose / fichiers bruts).
- repair_french : réparation des accents cassés par l'extraction PDF (heuristique).
- clean_document : applique repair_french aux seuls champs de texte d'un document.
"""

import re
import unicodedata
from typing import Any, Dict

_INVISIBLE = str.maketrans({"\ufeff": None, "\u200b": None, "\xa0": " "})


def _strip_control_chars(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").translate(_INVISIBLE)
    return "".join(c for c in text if c in "\n\t" or ord(c) >= 32)


def normalize_source(text: str) -> str:
    """Normalise un fichier brut (code, YAML, Markdown...) en conservant l'indentation."""
    lines = (line.rstrip() for line in _strip_control_chars(text).split("\n"))
    return "\n".join(lines).strip("\n")


def normalize_text(text: str) -> str:
    """Normalise de la prose : espaces, lignes vides, caractères invisibles."""
    text = re.sub(r" {2,}", " ", _strip_control_chars(text))
    text = "\n".join(line.strip() for line in text.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


# --- Accents détachés : "r´ eseau", "Mod` ele", "contrˆole" -------------------

_COMBINING = {"´": "\u0301", "`": "\u0300", "ˆ": "\u0302", "^": "\u0302", "¨": "\u0308", "¸": "\u0327"}


def _compose(match: re.Match) -> str:
    accent, letter = match.group(1), match.group(2)
    if accent is None:  # `code` : laissé tel quel
        return match.group(0)
    if accent == "´" and letter in "aA":  # "á" n'existe pas en français
        accent = "`"
    return unicodedata.normalize("NFC", letter + _COMBINING[accent])


_DETACHED_ACCENTS = [
    # ´ ˆ ¨ ¸ n'existent pas isolément dans un texte normal : toujours un accent cassé
    re.compile(r"([´]) ?([aeiouAEIOU])"),
    re.compile(r"([ˆ]) ?([aeiouAEIOU])"),
    re.compile(r"([¨]) ?([eiuEIU])"),
    re.compile(r"([¸]) ?([cC])"),
    # ` et ^ ont un sens en Markdown/maths (`code`, e^x) : contexte obligatoire.
    # Un `code` complet est reconnu en premier et préservé.
    re.compile(r"(?<![^\W\d_])`[^\s`](?:[^`\n]*[^\s`])?`(?![^\W\d_])"
               r"|(?:(?<=[^\W\d_])(?=` ?[aeuAEU][^\W\d_])"          # modèle, très
               r"|(?<!\S)(?=` ?[aA]\b)"                             # à
               r"|(?:(?<=\b[dD]éj)|(?<=\b[vV]oil)|(?<=\b[lL]))(?=` ?a\b)"  # déjà, voilà, là
               r"|(?<=\b[oO])(?=` ?u\b))"                          # où
               r"(`) ?([aeuAEU])"),
    re.compile(r"(?<=[^\W\d_]{2})(\^) ?([aeiou])(?=[^\W\d_])"),
    re.compile(r"(?<=[^\W\d_])(\^) ?([aeou])(?=[^\W\d_]{2})"),
]

# --- Mots coupés : (motif insensible à la casse, mot correct en minuscules) ---

_BROKEN_WORDS = [(re.compile(rf"\b{pattern}\b", re.IGNORECASE), word) for pattern, word in [
    (r"syst\s+eme(s?)", "système"),
    (r"probl\s+eme(s?)", "problème"),
    (r"algorith\s+me(s?)", "algorithme"),
    (r"compl\s+exit\s+e(s?)", "complexité"),
    (r"d\s+efinition(s?)", "définition"),
    (r"d\s+efinir()", "définir"),
    (r"d\s+efini(s?)", "défini"),
    (r"mod\s+ele(s?)", "modèle"),
    (r"th\s+eor\s*[eè]me(s?)", "théorème"),
    (r"m\s+ethode(s?)", "méthode"),
    (r"r\s+eseau(x?)", "réseau"),
    (r"don\s+nees()", "données"),
    (r"elec\s+tronique(s?)", "électronique"),
    (r"pro\s+c[eé]dure(s?)", "procédure"),
    (r"fon\s+ction(s?)", "fonction"),
    (r"ex\s+ecution(s?)", "exécution"),
    (r"contr\s+[oô]le(s?)", "contrôle"),
]]

# --- Accents oubliés. Les homographes anglais (general, equation, evolution,
# telecommunication) sont exclus : certains cours sont en anglais. ------------

MISSING_ACCENTS = [(re.compile(rf"\b([{p[0]}{p[0].upper()}]){p[1:]}\b"), word) for p, word in [
    (r"reseau(x?)", "réseau"),
    (r"modele(s?)", "modèle"),
    (r"systeme(s?)", "système"),
    (r"etudiant(s|es|e)?", "étudiant"),
    (r"electronique(s?)", "électronique"),
    (r"generale(s?)", "générale"),
    (r"etat(s?)", "état"),
    (r"etape(s?)", "étape"),
    (r"equipe(s?)", "équipe"),
    (r"energie(s?)", "énergie"),
]]


def _match_case(word: str, original: str) -> str:
    if len(original) > 1 and original.isupper():
        return word.upper()
    return word[0].upper() + word[1:] if original[0].isupper() else word


_LIGATURES = str.maketrans({
    "ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl",
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "«": '"', "»": '"',
})

_LAYOUT = [
    # Numéros de diapositive "2/41" : ligne entière, ou pied de la dernière ligne.
    # Ailleurs, "1/2" est une fraction ou une date.
    (re.compile(r"^[ \t]*\d+/\d+[ \t]*(?:\n|\Z)", re.MULTILINE), ""),
    (re.compile(r"\n[ \t]*\d+/\d+[ \t]+(?=[^\n]*\Z)"), "\n"),
    # Plan numéroté collé : "\n1Plan" -> "\n1. Plan"
    (re.compile(r"\n(\d+)([A-ZÀ-Ý][a-zà-ÿ])"), r"\n\1. \2"),
    # "l' algorithme" -> "l'algorithme" (pas "l' a", ambigu)
    (re.compile(r"\b([LlDdNnMmTtSsCcJj]|[Qq]u)' +(?=[a-zà-ÿœæ]{2})"), r"\1'"),
    (re.compile(r" +([.,])(?=\s|\Z)"), r"\1"),
]


def repair_french(text: str) -> str:
    """Répare un texte français dégradé par l'extraction PDF."""
    if not text:
        return text
    text = _strip_control_chars(text).translate(_LIGATURES)
    for pattern in _DETACHED_ACCENTS:
        text = pattern.sub(_compose, text)
    for pattern, word in _BROKEN_WORDS:
        text = pattern.sub(lambda m, w=word: _match_case(w + (m.group(1) or ""), m.group(0)), text)
    for pattern, word in MISSING_ACCENTS:
        text = pattern.sub(lambda m, w=word: _match_case(w, m.group(1)) + (m.group(2) or ""), text)
    # "oeu" est toujours une ligature en français ; "oe" seul non (coefficient, poème)
    text = re.sub(r"oe(?=u)|\boe(?=il)", "œ", text)
    text = re.sub(r"O[eE](?=[uU])|\bO[eE](?=[iI][lL])", "Œ", text)
    for pattern, replacement in _LAYOUT:
        text = pattern.sub(replacement, text)
    return normalize_text(text)


def text_fields(document: Dict[str, Any]):
    """Itère sur (conteneur, clé, chemin) de chaque champ de prose d'un document.

    Seuls les PDF et Word sont concernés : les fichiers code et texte ne subissent pas
    d'extraction, et les métadonnées (nom, chemin...) servent de référence.
    """
    if document.get("filetype") not in ("pdf", "docx"):
        return
    if isinstance(document.get("full_text"), str):
        yield document, "full_text", "full_text"
    for group in ("pages", "paragraphs"):
        for i, item in enumerate(document.get(group) or []):
            if isinstance(item.get("text"), str):
                yield item, "text", f"{group}[{i}].text"


def clean_document(document: Dict[str, Any]) -> Dict[str, Any]:
    """Nettoie sur place les champs de texte d'un document JSON."""
    for container, key, _ in text_fields(document):
        container[key] = repair_french(container[key])
    return document
