import io
import logging
import zipfile

import pytest
import requests

import celene_scraper
from Celene_parser import CASAuth, CeleneParser, set_debug
from Celene_parser.utils import filename_from_headers, query_id, sanitize_filename

BASE = "https://celene.test"
PROFILE = f"""<li class="contentnode"><dl><dt>Profils de cours</dt><dd><ul>
<li><a href="{BASE}/user/view.php?id=1&course=7">Réseaux: TP</a></li>
<li><a href="{BASE}/user/profile.php?showallcourses=0">Voir moins</a></li></ul></dd></dl></li>"""


def activity(kind, id_, name, label):
    return (f'<li><a class="aalink stretched-link" href="{BASE}/mod/{kind}/view.php?id={id_}">'
            f'<span class="instancename">{name}<span class="accesshide"> {label}</span></span></a></li>')


COURSE = ('<ul class="topics"><li><h3 class="sectionname">S1</h3><ul class="section">'
          + activity("resource", 1, "Cours 1", "Fichier") + activity("folder", 2, "TD", "Dossier")
          + activity("url", 3, "Lien", "URL") + "</ul></li></ul>")


def zip_bytes():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("td1.txt", "exercice")
    return buffer.getvalue()


class FakeSession:
    def __init__(self):
        self.cookies, self.urls = [], []
        self.pages = {
            "/user/profile.php?showallcourses=1": (PROFILE.encode(), {}),
            "/course/view.php?id=7": (COURSE.encode(), {}),
            "/mod/resource/view.php?id=1": (b"%PDF", {"content-disposition": 'inline; filename="cours 1.pdf"'}),
            "/mod/folder/download_folder.php?id=2": (
                zip_bytes(), {"content-disposition": "attachment; filename*=UTF-8''TD%20%C3%A9.zip"}),
        }

    def get(self, url, **_):
        path = url.removeprefix(BASE)
        self.urls.append(path)
        response = requests.Response()
        body, headers = self.pages.get(path, (b"", {}))
        response.status_code = 200 if path in self.pages else 404
        response.raw, response.encoding = io.BytesIO(body), "utf-8"
        response.headers.update(headers)
        return response


@pytest.fixture
def make_scraper(tmp_path, monkeypatch):
    conf = tmp_path / "celene.conf"
    conf.write_text(f"[scraper]\nuser = bob\npwd = S3%cret\nroot_dir = {tmp_path / 'Data'}\nbase_url = {BASE}/\n")
    monkeypatch.setattr(CASAuth, "login_to_cas", lambda self, *a: 1)

    def make(**options):
        scraper = celene_scraper.CeleneScraper(celene_scraper.CeleneScraperConfig(str(conf)), **options)
        scraper.parser._ensure_cas().session = FakeSession()
        return scraper, scraper.parser.cas_auth.session
    return make


def downloads(session):
    return [u for u in session.urls if "/mod/" in u]


def test_downloads_once_then_only_what_is_missing(make_scraper, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(celene_scraper.FileEntry, "open_link", staticmethod(opened.append))
    course = tmp_path / "Data" / "Réseaux_ TP"

    scraper, session = make_scraper()
    scraper.scrape_all()
    assert (course / "cours 1.pdf").read_bytes() == b"%PDF"
    assert (course / "TD é" / "td1.txt").read_text() == "exercice"
    assert sorted(p.name for p in course.iterdir()) == ["TD é", "cours 1.pdf"]
    assert len(downloads(session)) == 2 and opened == []

    scraper, session = make_scraper()
    scraper.scrape_all()
    assert downloads(session) == []

    (course / "cours 1.pdf").unlink()
    scraper, session = make_scraper()
    scraper.scrape_specific_course("7")
    assert downloads(session) == ["/mod/resource/view.php?id=1"]

    scraper, session = make_scraper(use_cache=False, open_links=True)
    scraper.scrape_all()
    assert len(downloads(session)) == 2 and len(opened) == 1


def test_config(make_scraper, tmp_path):
    scraper, _ = make_scraper()
    assert scraper.config.pwd == "S3%cret"
    assert scraper.parser._ensure_cas().services["Celene"] == "https%3A%2F%2Fcelene.test%2Flogin%2Findex.php"
    bad = tmp_path / "bad.conf"
    bad.write_text("[scraper]\nuser = a\npwd = b\nbase_url = link web insa cvl\n")
    with pytest.raises(ValueError, match="base_url"):
        celene_scraper.CeleneScraperConfig(str(bad))


def test_failed_login_raises(make_scraper, monkeypatch):
    monkeypatch.setattr(CASAuth, "login_to_cas", lambda self, *a: -1)
    with pytest.raises(ConnectionError):
        make_scraper()[0].scrape_all()


def test_debug_log_never_contains_the_password(caplog, monkeypatch):
    def refuse(*a, **k):
        raise requests.ConnectionError("down")
    monkeypatch.setattr(requests.Session, "get", refuse)
    set_debug(True)
    try:
        with caplog.at_level(logging.DEBUG, logger="celene_parser"):
            parser = CeleneParser([], ".")
            parser.set_credentials(("bob", "S3cret"))
            assert parser.login_to_celene() is False
    finally:
        set_debug(False)
    assert "down" in caplog.text and "S3cret" not in caplog.text


@pytest.mark.parametrize("header, name", [
    ('attachment; filename="a;b.pdf"', "a;b.pdf"),
    ('attachment; filename="été.pdf"'.encode().decode("latin-1"), "été.pdf"),
    ("attachment; filename*=UTF-8''%C3%A9t%C3%A9.zip", "été.zip"),
    ('attachment; filename="../../evil.exe"', "_.._evil.exe"),
    ("inline", None),
])
def test_filename_from_headers(header, name):
    assert filename_from_headers({"content-disposition": header}) == name


def test_url_and_name_helpers():
    assert query_id("https://x/?id=12") == 12
    assert query_id("https://x/?course=abc", "course") is None
    long = sanitize_filename("a" * 300 + ".pdf")
    assert len(long) <= 200 and long.endswith(".pdf")
