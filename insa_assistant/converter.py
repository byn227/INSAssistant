"""Conversion des documents de cours (PDF, Word, code, texte) en JSON."""

import json
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import docx
from pypdf import PdfReader

from .json_store import REPORT_NAME, write_json
from .text_cleaning import normalize_source, normalize_text

LANGUAGES = {
    '.c': 'C', '.cpp': 'C++', '.h': 'C/C++ Header', '.hpp': 'C++ Header', '.py': 'Python',
    '.java': 'Java', '.js': 'JavaScript', '.ts': 'TypeScript', '.go': 'Go', '.rs': 'Rust',
    '.rb': 'Ruby', '.php': 'PHP', '.swift': 'Swift', '.kt': 'Kotlin', '.scala': 'Scala',
    '.sh': 'Shell', '.bash': 'Shell', '.sql': 'SQL', '.r': 'R', '.m': 'MATLAB', '.asm': 'Assembly',
}

# .log et .json sont volontairement exclus (fichiers système/cache)
EXTENSIONS = {
    'pdf': {'.pdf'},
    'docx': {'.docx', '.doc'},
    'code': set(LANGUAGES),
    'text': {'.txt', '.md', '.markdown', '.rst', '.tex', '.csv', '.xml', '.html', '.css',
             '.yaml', '.yml', '.ini', '.conf', '.config', '.properties'},
}
FILETYPES = {ext: filetype for filetype, extensions in EXTENSIONS.items() for ext in extensions}


class ConversionError(Exception):
    """Échec de conversion avec un code de raison pour le rapport."""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(detail or reason)
        self.reason = reason


def get_file_type(path: Path) -> Optional[str]:
    return FILETYPES.get(path.suffix.lower())


# --- Extracteurs : chacun renvoie les champs propres à son type ---------------

def extract_pdf(path: Path, clean: Callable[[str], str]) -> Dict:
    reader = PdfReader(path)
    if reader.is_encrypted and not reader.decrypt(""):
        raise ConversionError('encrypted_pdf', "PDF chiffré (mot de passe requis)")

    pages = []
    for number, page in enumerate(reader.pages, 1):
        entry = {"page": number, "text": ""}
        try:
            entry["text"] = clean(page.extract_text() or "")
        except Exception as e:  # une page illisible ne doit pas perdre tout le document
            entry["error"] = str(e)
        pages.append(entry)

    info = reader.metadata or {}
    return {
        "metadata": {
            "title": str(info.get('/Title') or ''),
            "author": str(info.get('/Author') or ''),
            "num_pages": len(pages),
        },
        "pages": pages,
        "full_text": "\n\n".join(p["text"] for p in pages),
    }


def _convert_legacy_doc(path: Path, out_dir: Path) -> Path:
    """Convertit un .doc en .docx avec LibreOffice ou unoconv."""
    out_path = out_dir / f"{path.stem}.docx"
    if soffice := shutil.which('soffice'):
        cmd = [soffice, '--headless', '--convert-to', 'docx', '--outdir', str(out_dir), str(path)]
    elif unoconv := shutil.which('unoconv'):
        cmd = [unoconv, '-f', 'docx', '-o', str(out_path), str(path)]
    else:
        raise ConversionError('unsupported_legacy_doc',
                              "Installer LibreOffice (soffice) ou unoconv pour convertir les .doc")
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if result.returncode != 0 or not out_path.exists():
        raise ConversionError('doc_legacy_conversion_failed', result.stderr.strip() or result.stdout.strip())
    return out_path


def extract_docx(path: Path, clean: Callable[[str], str]) -> Dict:
    is_legacy = path.suffix.lower() == '.doc'
    with tempfile.TemporaryDirectory(prefix='doc_convert_') as tmp:
        document = docx.Document(str(_convert_legacy_doc(path, Path(tmp)) if is_legacy else path))

    paragraphs = [
        {"paragraph_num": i, "text": clean(p.text), "style": p.style.name if p.style else "Normal"}
        for i, p in enumerate(document.paragraphs, 1) if p.text.strip()
    ]
    core = document.core_properties
    metadata = {
        "title": core.title or '',
        "author": core.author or '',
        "subject": core.subject or '',
        "created": core.created.isoformat() if core.created else '',
        "modified": core.modified.isoformat() if core.modified else '',
        "num_paragraphs": len(paragraphs),
    }
    if is_legacy:
        metadata["converted_from_doc"] = True
    return {
        "metadata": metadata,
        "paragraphs": paragraphs,
        "full_text": "\n\n".join(p["text"] for p in paragraphs),
    }


def read_text(path: Path) -> Tuple[str, str]:
    """Lit un fichier texte d'encodage inconnu ; renvoie (contenu, encodage)."""
    raw = path.read_bytes()
    # latin-1 accepte tous les octets : il doit rester en dernier
    for encoding in ('utf-8-sig', 'cp1252', 'latin-1'):
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    raise AssertionError("latin-1 decodes any byte sequence")


def extract_plain(path: Path, clean: Callable[[str], str]) -> Dict:
    """Fichiers code et texte."""
    content, encoding = read_text(path)
    content = clean(content)
    lines = content.split('\n')
    extension = path.suffix.lower()
    data = {
        "extension": extension,
        "metadata": {
            "num_lines": len(lines),
            "num_chars": len(content),
            "encoding": encoding,
            "size_bytes": path.stat().st_size,
        },
        "content": content,
        "lines": lines,
    }
    if extension in LANGUAGES:
        data["language"] = LANGUAGES[extension]
    return data


EXTRACTORS = {'pdf': extract_pdf, 'docx': extract_docx, 'code': extract_plain, 'text': extract_plain}


class UniversalConverter:
    """Convertit une arborescence de documents en arborescence JSON."""

    def __init__(self, source_dir, target_dir, clean_text: bool = True, force: bool = False):
        self.source_dir = Path(source_dir)
        self.target_dir = Path(target_dir)
        self.clean_text = clean_text
        self.force = force
        self.stats = {t: {"total": 0, "success": 0, "failed": 0, "skipped": 0} for t in EXTENSIONS}
        self.failures: List[Dict] = []

    def json_path(self, path: Path) -> Path:
        """Garde l'extension d'origine : main.c et main.h ne partagent pas main.json."""
        relative = path.relative_to(self.source_dir)
        return self.target_dir / relative.with_name(relative.name + '.json')

    def _adopt_legacy_output(self, path: Path, json_path: Path) -> None:
        """Renomme une sortie de l'ancien schéma (main.json) si elle provient bien de `path`."""
        legacy = json_path.with_name(path.stem + '.json')
        # Les anciennes versions supprimaient l'indentation des fichiers code et texte :
        # ceux-là sont reconvertis
        if json_path.exists() or not legacy.exists():
            return
        try:
            data = json.loads(legacy.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return
        if not isinstance(data, dict) or data.get('filename') != path.name:
            return
        if data.get('filetype') in ('code', 'text'):
            legacy.unlink()
        else:
            legacy.replace(json_path)

    def extract(self, path: Path, filetype: str) -> Dict:
        if self.clean_text:
            clean = normalize_source if filetype in ('code', 'text') else normalize_text
        else:
            clean = str
        return {
            "filename": path.name,
            "filepath": str(path.relative_to(self.source_dir)),
            "filetype": filetype,
            "extracted_at": datetime.now().isoformat(),
            **EXTRACTORS[filetype](path, clean),
        }

    def convert_file(self, path: Path) -> str:
        """Convertit un fichier ; renvoie 'success', 'skipped' ou 'failed'."""
        filetype = get_file_type(path)
        json_path = self.json_path(path)
        self._adopt_legacy_output(path, json_path)

        if json_path.exists() and not self.force:
            outcome = "skipped"
        else:
            try:
                write_json(json_path, self.extract(path, filetype))
                outcome = "success"
            except Exception as e:
                outcome = "failed"
                self.failures.append({
                    "filetype": filetype,
                    "file": str(path.relative_to(self.source_dir)),
                    "reason": getattr(e, 'reason', f'{filetype}_error'),
                    "error": str(e),
                })
        self.stats[filetype][outcome] += 1
        return outcome

    def convert_all(self) -> Dict:
        """Convertit tous les fichiers supportés et écrit le rapport des échecs."""
        files = sorted(p for p in self.source_dir.rglob('*') if p.is_file() and get_file_type(p))
        print(f"🔍 {len(files)} supported files in {self.source_dir}")

        for i, path in enumerate(files, 1):
            self.stats[get_file_type(path)]["total"] += 1
            outcome = self.convert_file(path)
            detail = f" ({self.failures[-1]['error']})" if outcome == "failed" else ""
            print(f"[{i}/{len(files)}] {outcome:<7} {path.relative_to(self.source_dir)}{detail}")

        self._print_stats()
        self._write_report()
        return self.stats

    def _print_stats(self) -> None:
        print("=" * 60)
        for filetype, s in self.stats.items():
            if s['total']:
                print(f"{filetype.upper():<5} total {s['total']}, success {s['success']}, "
                      f"skipped {s['skipped']}, failed {s['failed']}")
        print("=" * 60)

    def _write_report(self) -> None:
        report_path = self.target_dir / REPORT_NAME
        if self.failures:
            write_json(report_path, {'stats': self.stats, 'failures': self.failures})
            print(f"📝 Failure report: {report_path}")
        else:
            report_path.unlink(missing_ok=True)
