import json

import docx
import pytest
from pypdf import PdfWriter

import check_cleaned_text
import clean_json_text
import insa_assistant.converter as converter_module
from insa_assistant.converter import UniversalConverter, read_text
from insa_assistant.json_store import InvalidDocument, iter_documents, read_document, write_json


@pytest.fixture
def dirs(tmp_path):
    source, target = tmp_path / "Data", tmp_path / "Data_json"
    (source / "cours").mkdir(parents=True)
    target.mkdir()
    return source, target


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_converts_every_type_without_name_collision(dirs):
    source, target = dirs
    (source / "cours/main.c").write_text("int main() {\n    return 0;\n}\n")
    (source / "cours/main.h").write_text("#pragma once\n")
    (source / "conf.YAML").write_text("a:\n  b: 1\n")
    document = docx.Document()
    document.add_paragraph("Bonjour  Word")
    document.save(str(source / "main.docx"))
    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    writer.write(source / "main.pdf")

    stats = UniversalConverter(source, target).convert_all()

    assert sum(s["success"] for s in stats.values()) == 5
    assert {p.name for p in iter_documents(target)} == {
        "main.c.json", "main.h.json", "conf.YAML.json", "main.docx.json", "main.pdf.json"}
    assert load(target / "cours/main.c.json")["content"] == "int main() {\n    return 0;\n}"
    assert load(target / "conf.YAML.json")["content"] == "a:\n  b: 1"
    assert load(target / "main.docx.json")["full_text"] == "Bonjour Word"
    assert load(target / "main.pdf.json")["metadata"]["num_pages"] == 1

    again = UniversalConverter(source, target).convert_all()
    assert sum(s["skipped"] for s in again.values()) == 5
    forced = UniversalConverter(source, target, force=True).convert_all()
    assert sum(s["success"] for s in forced.values()) == 5


def test_encrypted_and_broken_files_are_reported(dirs, monkeypatch):
    source, target = dirs
    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    writer.encrypt("secret", algorithm="AES-256")
    writer.write(source / "locked.pdf")
    (source / "bad.docx").write_bytes(b"not a zip")
    (source / "old.doc").write_bytes(b"legacy")
    monkeypatch.setattr(converter_module.shutil, "which", lambda name: None)

    UniversalConverter(source, target).convert_all()

    reasons = {f["file"]: f["reason"] for f in load(target / "conversion_report.json")["failures"]}
    assert reasons == {"locked.pdf": "encrypted_pdf", "bad.docx": "docx_error", "old.doc": "unsupported_legacy_doc"}
    assert iter_documents(target) == []


def test_legacy_outputs_are_reused_or_reconverted(dirs):
    source, target = dirs
    for name in ("a.pdf", "b.py"):
        (source / name).write_text("if x:\n    y")
    write_json(target / "a.json", {"filename": "a.pdf", "filetype": "pdf"})
    write_json(target / "b.json", {"filename": "b.py", "filetype": "code", "content": "if x:\ny"})
    stats = UniversalConverter(source, target).convert_all()
    assert stats["pdf"]["skipped"] == 1 and stats["code"]["success"] == 1
    assert sorted(p.name for p in target.iterdir()) == ["a.pdf.json", "b.py.json"]


def test_read_text_detects_windows_encoding(tmp_path):
    path = tmp_path / "f.txt"
    path.write_bytes("l’été à 5 €".encode("cp1252"))
    assert read_text(path) == ("l’été à 5 €", "cp1252")


def test_corrupted_json_is_rejected_and_left_untouched(tmp_path):
    good, bad = tmp_path / "good.json", tmp_path / "bad.json"
    write_json(good, {"filename": "good.pdf", "filetype": "pdf", "full_text": "un r´ eseau " * 20})
    bad.write_text('{"filename": "x", ' + "x" * 200)
    with pytest.raises(InvalidDocument):
        read_document(bad)
    before = bad.read_bytes()
    assert check_cleaned_text.check_directory(tmp_path) == 2
    assert clean_json_text.clean_directory(tmp_path) == 1
    assert bad.read_bytes() == before
    assert "un réseau" in load(good)["full_text"]
    assert check_cleaned_text.check_directory(tmp_path) == 1
