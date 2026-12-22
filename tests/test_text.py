import pytest

from insa_assistant.chunking import Chunker, chunk_document
from insa_assistant.text_cleaning import clean_document, normalize_source, normalize_text, repair_french
from insa_assistant.text_quality import check_text


@pytest.mark.parametrize("broken, fixed", [
    ("un r´ eseau", "un réseau"),
    ("Le Mod` ele OSI", "Le Modèle OSI"),
    ("contrˆole", "contrôle"),
    ("m^eme r^ole", "même rôle"),
    ("c'est d´ej` a l`a o`u", "c'est déjà là où"),
    ("fran¸cais", "français"),
    ("grˆace ` a la m´ ethode du probl` eme", "grâce à la méthode du problème"),
    ("Syst  eme et syst eme", "Système et système"),
    ("Th  eor  eme", "Théorème"),
    ("les reseaux, un Etat, des etudiantes", "les réseaux, un État, des étudiantes"),
    ("coeur, noeud, oeuvre, oeil", "cœur, nœud, œuvre, œil"),
    ("l’ algorithme “oui” eﬃcace", "l'algorithme \"oui\" efficace"),
    ("Outline\n1Plan du Cours\n6Conclusion\n2/41 Adrien Boiret", "Outline\n1. Plan du Cours\n6. Conclusion\nAdrien Boiret"),
    ("Titre\n3/41\nSuite", "Titre\nSuite"),
])
def test_repairs_broken_text(broken, fixed):
    assert repair_french(broken) == fixed


@pytest.mark.parametrize("text", [
    "le coefficient coexiste avec un poème",
    "we're here, 'base' value",
    "e^x + x^i",
    "la moitié 1/2 de x, le 12/10 au soir",
    "java.util.List et Foo.Bar",
    "the general equation of evolution",
    "tapez `apt update` ensuite, ou `a` et `ls` avec `cd`",
    "Attention ! Vraiment ? Oui : là",
])
def test_leaves_valid_text_alone(text):
    assert repair_french(text) == text


def test_normalize():
    code = "def f():\r\n    if 1:  \n\treturn  2\n"
    assert normalize_source(code) == "def f():\n    if 1:\n\treturn  2"
    assert normalize_text("  a   b\xa0c \n\n\n\n d\ufeff") == "a b c\n\nd"


def test_clean_document_only_touches_extracted_text():
    pdf = {"filename": "etat_noeud.pdf", "filetype": "pdf", "full_text": "un noeud",
           "pages": [{"page": 1, "text": "un noeud"}]}
    clean_document(pdf)
    assert (pdf["filename"], pdf["full_text"], pdf["pages"][0]["text"]) == ("etat_noeud.pdf", "un nœud", "un nœud")
    code = {"filename": "a.py", "filetype": "code", "content": "etat = noeud"}
    assert clean_document(dict(code)) == code


def test_quality_check_agrees_with_cleaner():
    text = "un r´ eseau et un systeme, la ﬁn"
    assert len(check_text(text)) == 3
    assert check_text(repair_french(text)) == []


def test_chunker_covers_text_without_duplicate_tail():
    assert len(Chunker(512, 80).split("x" * 500)) == 1
    words = " ".join(f"mot{i}." for i in range(500))
    chunks = Chunker(200, 40).split(words)
    assert all(len(c) <= 200 for c in chunks)
    assert all(f"mot{i}." in " ".join(chunks) for i in range(500))


@pytest.mark.parametrize("size, overlap", [(100, 100), (100, 80), (0, 0), (100, -1)])
def test_chunker_rejects_settings_that_never_advance(size, overlap):
    with pytest.raises(ValueError):
        Chunker(size, overlap)


def test_chunk_document_types():
    text = "Une phrase assez longue pour dépasser le minimum de cinquante caractères."
    pdf = {"filename": "a.pdf", "filepath": "c/a.pdf", "filetype": "pdf", "metadata": {"num_pages": 2},
           "pages": [{"page": 1, "text": text}, {"page": 2, "text": text}]}
    payloads = chunk_document(pdf, Chunker())
    assert [(p["page"], p["chunk_id"], p["source_path"]) for p in payloads] == [(1, 0, "c/a.pdf"), (2, 1, "c/a.pdf")]
    assert len(chunk_document({"filename": "a.docx", "filetype": "docx", "full_text": text}, Chunker())) == 1
    with pytest.raises(ValueError):
        chunk_document({"filetype": "image"}, Chunker())
