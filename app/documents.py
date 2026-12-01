"""Long documents: the text out of the file, parts of a readable size, and the index turn and tool through which a model reads them."""
import io
import json
import math
import re
import urllib.request
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from .config import SWAP, embedding_model, swap_headers

PART_CHARS = 6000
CHARS_PER_TOKEN = 3.5
PICTURE_SIDE = 200
PICTURES_PER_DOCUMENT = 10
WHOLE_SHARE = 0.5
WORD_NAMESPACE = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
TEXT_SUFFIXES = ('.txt', '.md', '.markdown', '.csv', '.json', '.html', '.htm', '.docx', '.pdf', '.py', '.js', '.ts', '.yaml', '.yml', '.xml', '.log')


def extract_text(name, data, describe_picture=None):
    """The file's text; with `describe_picture`, a PDF's pictures are described into the text after their page's text."""
    suffix = Path(name).suffix.lower()
    if suffix == '.pdf':
        return pdf_text(data, describe_picture)
    if suffix == '.docx':
        with zipfile.ZipFile(io.BytesIO(data)) as bundle:
            root = ElementTree.fromstring(bundle.read('word/document.xml'))
        return '\n\n'.join(''.join(run.text or '' for run in paragraph.iter(WORD_NAMESPACE + 't')) for paragraph in root.iter(WORD_NAMESPACE + 'p'))
    text = data.decode('utf-8', 'replace')
    if suffix in ('.html', '.htm'):
        text = re.sub(r'<(script|style)[^>]*>.*?</\1>', ' ', text, flags=re.S | re.I)
        text = re.sub(r'<br\s*/?>|</p>|</div>|</h\d>|</li>|</tr>', '\n\n', text, flags=re.I)
        text = re.sub(r'<[^>]+>', ' ', text)
    return text


def pdf_text(data, describe_picture):
    """Each page's text, followed by what its pictures show: up to PICTURES_PER_DOCUMENT pictures of at least PICTURE_SIDE pixels each way, so
    logos and icons are left out and a scanned page gets its content from the describer, which reads text in pictures too."""
    from pypdf import PdfReader
    pages = []
    described = 0
    for page in PdfReader(io.BytesIO(data)).pages:
        text = page.extract_text() or ''
        for picture in (page.images if describe_picture else []):
            image = decoded(picture)
            if image and described < PICTURES_PER_DOCUMENT and min(image.size) >= PICTURE_SIDE:
                described += 1
                buffer = io.BytesIO()
                image.convert('RGB').save(buffer, 'PNG')
                caption = describe_picture(buffer.getvalue())
                text += f'\n\n[Picture: {caption}]' if caption else ''
        pages.append(text)
    return '\n\n'.join(pages)


def decoded(picture):
    try:
        return picture.image
    except (NotImplementedError, ValueError, OSError):
        # Note: a picture in an encoding pypdf cannot decode (JBIG2, some CCITT) is left out instead of failing the whole document.
        return None


def split_into_parts(text, size=PART_CHARS):
    """Parts of about `size` characters, cut between paragraphs; a paragraph longer than a part is cut where it must be."""
    parts, current = [], ''
    for paragraph in (piece.strip() for piece in re.split(r'\n\s*\n', text) if piece.strip()):
        while len(paragraph) > size:
            if current:
                parts.append(current)
                current = ''
            parts.append(paragraph[:size])
            paragraph = paragraph[size:]
        if current and len(current) + len(paragraph) + 2 > size:
            parts.append(current)
            current = paragraph
        else:
            current = f'{current}\n\n{paragraph}' if current else paragraph
    if current:
        parts.append(current)
    return parts


def fits_whole(text, context):
    """A document that takes at most WHOLE_SHARE of the model's memory is read whole: the model sees all of it with every question, the rest
    of the memory stays for the conversation."""
    return bool(context) and len(text) / CHARS_PER_TOKEN <= context * WHOLE_SHARE


def document_text_turn(document):
    text = '\n\n'.join(part['text'] for part in document['parts'])
    return f"(I uploaded the document \"{document['name']}\". Its full text:\n\n{text})"


def document_index_turn(document, listed=80):
    lines = [f"part {index}: {part['summary']}" for index, part in enumerate(document['parts'][:listed], 1)]
    more = f"\n(and {len(document['parts']) - listed} more parts)" if len(document['parts']) > listed else ''
    return (f"(I uploaded the document \"{document['name']}\", read in {len(document['parts'])} parts. Its index:\n" + '\n'.join(lines) + more
            + "\nWhen a summary is not enough, read a part in full with the tool read_document_part, giving the document name and the part number.)")


def document_tools(documents):
    documents = [document for document in documents if not document.get('whole')]
    if not documents:
        return {}
    tool = {'name': 'read_document_part', 'description': 'Read one part of a document the user uploaded, in full. Parts are numbered from 1 as in the document\'s index; '
                                                           'read the parts whose summaries match the question before answering.',
            'inputSchema': {'type': 'object', 'properties': {'document': {'type': 'string', 'description': 'the document name as in the index'},
                                                             'part': {'type': 'integer', 'description': 'the part number, from 1'}}, 'required': ['document', 'part']}}
    return {'read_document_part': (DocumentReader(documents), tool)}


class DocumentReader:
    def __init__(self, documents):
        self.documents = documents

    def call(self, name, arguments):
        wanted = str(arguments.get('document', '')).strip().lower()
        document = next((candidate for candidate in self.documents if candidate['name'].lower() == wanted or candidate['id'] == wanted), None)
        if document is None:
            document = self.documents[0] if len(self.documents) == 1 else None
        if document is None:
            return 'No document with that name. The documents here are: ' + ', '.join(candidate['name'] for candidate in self.documents)
        try:
            number = int(arguments.get('part', 0))
        except (TypeError, ValueError):
            number = 0
        if not 1 <= number <= len(document['parts']):
            return f"There is no part {number}; \"{document['name']}\" has {len(document['parts'])} parts."
        return f"Part {number} of \"{document['name']}\":\n\n{document['parts'][number - 1]['text']}"


def embed(texts):
    """Vectors for the texts from the embedding model through llama-swap; None when no embedding model is set up."""
    model = embedding_model()
    if model is None or not texts:
        return None
    request = urllib.request.Request(f'{SWAP}/v1/embeddings', json.dumps({'model': model['id'], 'input': texts}).encode(), swap_headers())
    with urllib.request.urlopen(request, timeout=900) as response:
        rows = json.loads(response.read())['data']
    return [row['embedding'] for row in sorted(rows, key=lambda row: row['index'])]


def cosine(first, second):
    dot = sum(a * b for a, b in zip(first, second))
    norms = math.sqrt(sum(a * a for a in first)) * math.sqrt(sum(b * b for b in second))
    return dot / norms if norms else 0.0


def matching_parts(documents, vector, top=3, floor=0.35):
    """The parts closest to the question's vector, best first, from every document that has vectors."""
    scored = [(cosine(vector, part['vector']), document, index) for document in documents for index, part in enumerate(document['parts'], 1) if part.get('vector')]
    return [(document, index) for score, document, index in sorted(scored, key=lambda row: -row[0])[:top] if score >= floor]


def matches_turn(matches):
    """The best-matching parts in full, saying which share of each document they are, so a question about the whole document reads the rest."""
    shares = []
    for document in {document['id']: document for document, _ in matches}.values():
        numbers = [str(index) for candidate, index in matches if candidate['id'] == document['id']]
        shares.append(f"part{'s' if len(numbers) > 1 else ''} {', '.join(numbers)} of the {len(document['parts'])} parts of \"{document['name']}\"")
    share = '; '.join(shares)
    shown = '\n\n'.join(f"[{document['name']}, part {index}]\n{document['parts'][index - 1]['text']}" for document, index in matches)
    return (f"({share[0].upper()}{share[1:]} match{'' if len(matches) > 1 else 'es'} the question best, in full below. They are only that share of the "
            'document: for a question about the whole document, or about anything these parts do not show, read the other parts with '
            f'read_document_part before answering, and never fill a gap from the summaries alone.\n\n{shown})')
