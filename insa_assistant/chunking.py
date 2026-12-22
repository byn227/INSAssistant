"""Découpage des documents JSON en chunks prêts à indexer."""

from typing import Any, Dict, List

from .config import CHUNK_OVERLAP, CHUNK_SIZE

SEPARATORS = ['\n\n', '.\n', '. ', ' ! ', ' ? ', ' ; ', ' : ', '\n', ', ']
MIN_CHUNK_CHARS = 50
# On ne coupe sur un séparateur que s'il est au-delà de cette fraction du chunk
MIN_FILL = 0.7


class Chunker:
    """Découpe du texte en fenêtres qui se chevauchent."""

    def __init__(self, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP):
        # Au-delà, une fenêtre raccourcie sur un séparateur ne ferait plus avancer le curseur
        if size <= 0 or not 0 <= overlap < size * MIN_FILL:
            raise ValueError(f"overlap must be between 0 and {MIN_FILL:.0%} of a positive chunk size")
        self.size = size
        self.overlap = overlap

    def split(self, text: str) -> List[str]:
        chunks, start = [], 0
        while start < len(text):
            end = min(start + self.size, len(text))
            if end < len(text):
                end = self._cut_point(text, start, end)
            chunk = text[start:end].strip()
            if len(chunk) > MIN_CHUNK_CHARS:
                chunks.append(chunk)
            if end >= len(text):
                break
            start = end - self.overlap
        return chunks

    def _cut_point(self, text: str, start: int, end: int) -> int:
        for sep in SEPARATORS:
            pos = text.rfind(sep, start, end)
            if pos - start > self.size * MIN_FILL:
                return pos + len(sep)
        return end


def chunk_document(document: Dict[str, Any], chunker: Chunker) -> List[Dict[str, Any]]:
    """Transforme un document JSON en payloads {text, chunk_id, source_file, ...}."""
    filetype = document.get('filetype', 'unknown')
    info = document.get('metadata') or {}
    meta = {
        'source_file': document.get('filename', 'Unknown'),
        'source_path': document.get('filepath', document.get('filename', 'Unknown')),
        'filetype': filetype,
    }

    if filetype in ('pdf', 'docx'):
        meta.update(title=info.get('title', ''), author=info.get('author', ''))

    if filetype == 'pdf':
        meta['num_pages'] = info.get('num_pages', 0)
        sections = [(p.get('text') or '', {'page': p.get('page', 0)}) for p in document.get('pages', [])]
    elif filetype == 'docx':
        sections = [(document.get('full_text') or '', {})]
    elif filetype in ('code', 'text'):
        if filetype == 'code':
            meta['language'] = document.get('language', '')
        sections = [(document.get('content') or '', {})]
    else:
        raise ValueError(f"Unknown filetype: {filetype}")

    payloads = [{'text': text, **meta, **extra}
                for section, extra in sections for text in chunker.split(section)]
    for i, payload in enumerate(payloads):
        payload['chunk_id'] = i
    return payloads
