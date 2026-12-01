"""Documents: text out of the file, parts of a readable size, the index the model sees and the tool that reads a part."""
import io
import json
import zipfile

import app.documents
from app.documents import DocumentReader, cosine, document_index_turn, document_tools, embed, extract_text, matches_turn, matching_parts, split_into_parts


def docx_bytes(paragraphs):
    body = ''.join(f'<w:p><w:r><w:t>{text}</w:t></w:r></w:p>' for text in paragraphs)
    xml = f'<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>'
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as bundle:
        bundle.writestr('word/document.xml', xml)
    return out.getvalue()


def test_text_comes_out_of_plain_files_word_files_and_html():
    assert extract_text('notes.txt', 'Hello\n\nWorld'.encode()) == 'Hello\n\nWorld'
    assert extract_text('report.docx', docx_bytes(['First paragraph', 'Second one'])) == 'First paragraph\n\nSecond one'
    html = b'<html><head><style>p{}</style><script>x()</script></head><body><h1>Title</h1><p>One</p><p>Two</p></body></html>'
    assert [line.strip() for line in extract_text('page.html', html).split('\n\n') if line.strip()] == ['Title', 'One', 'Two']


def test_parts_cut_between_paragraphs_and_a_huge_paragraph_where_they_must():
    text = '\n\n'.join(['a' * 40, 'b' * 40, 'c' * 40, 'd' * 100])
    parts = split_into_parts(text, size=90)
    assert parts == ['a' * 40 + '\n\n' + 'b' * 40, 'c' * 40, 'd' * 90, 'd' * 10]
    assert split_into_parts('   \n\n  ') == []


def test_the_index_turn_lists_every_part_summary_and_names_the_tool():
    document = {'id': 'd1', 'name': 'report.pdf', 'parts': [{'summary': 'Intro.', 'text': '...'}, {'summary': 'Numbers.', 'text': '...'}]}
    turn = document_index_turn(document)
    assert '"report.pdf", read in 2 parts' in turn and 'part 1: Intro.' in turn and 'part 2: Numbers.' in turn and 'read_document_part' in turn
    long = {'id': 'd2', 'name': 'long.pdf', 'parts': [{'summary': f's{index}', 'text': ''} for index in range(90)]}
    assert '(and 10 more parts)' in document_index_turn(long)


def test_the_tool_reads_a_part_by_document_name_and_number_and_says_what_it_cannot_find():
    documents = [{'id': 'd1', 'name': 'Report.pdf', 'parts': [{'summary': 's', 'text': 'the first part'}, {'summary': 's', 'text': 'the second part'}]}]
    reader, tool = document_tools(documents)['read_document_part']
    assert tool['name'] == 'read_document_part'
    assert reader.call('read_document_part', {'document': 'report.pdf', 'part': 2}).endswith('the second part')
    assert reader.call('read_document_part', {'document': 'anything', 'part': 1}).endswith('the first part')
    assert 'has 2 parts' in reader.call('read_document_part', {'document': 'Report.pdf', 'part': 3})
    assert document_tools([]) == {}


def test_the_best_matching_parts_come_first_and_weak_matches_are_left_out():
    fox = {'id': 'd1', 'name': 'animals.txt', 'parts': [{'summary': 's', 'text': 'about foxes', 'vector': [1.0, 0.0, 0.0]},
                                                      {'summary': 's', 'text': 'about dogs', 'vector': [0.0, 1.0, 0.0]},
                                                      {'summary': 's', 'text': 'no vector yet'}]}
    assert matching_parts([fox], [0.9, 0.1, 0.0]) == [(fox, 1)]
    assert matching_parts([fox], [0.0, 0.0, 1.0]) == []
    assert round(cosine([1, 0], [1, 0]), 3) == 1.0 and cosine([0, 0], [1, 0]) == 0.0
    turn = matches_turn([(fox, 1)])
    assert turn.startswith('(Part 1 of the 3 parts of "animals.txt" matches the question best') and turn.endswith('[animals.txt, part 1]\nabout foxes)')
    assert 'read_document_part' in turn and 'whole document' in turn


def test_without_an_embedding_model_there_are_no_vectors(monkeypatch):
    monkeypatch.setattr(app.documents, 'embedding_model', lambda: None)
    assert embed(['anything']) is None


def pdf_bytes(lines):
    """A one-page PDF with these lines of text, written by hand: the smallest real file pypdf has to read."""
    content = 'BT /F1 12 Tf 72 720 Td ' + ' '.join(f'({line}) Tj 0 -16 Td' for line in lines) + ' ET'
    objects = ['<< /Type /Catalog /Pages 2 0 R >>', '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
               '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>',
               f'<< /Length {len(content)} >>\nstream\n{content}\nendstream', '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    document, offsets = '%PDF-1.4\n', []
    for number, body in enumerate(objects, 1):
        offsets.append(len(document))
        document += f'{number} 0 obj\n{body}\nendobj\n'
    table = len(document)
    document += f'xref\n0 {len(objects) + 1}\n0000000000 65535 f \n' + ''.join(f'{offset:010d} 00000 n \n' for offset in offsets)
    document += f'trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{table}\n%%EOF\n'
    return document.encode('latin-1')


def test_text_comes_out_of_a_pdf_line_by_line():
    assert extract_text('report.pdf', pdf_bytes(['Quarterly report', 'Revenue grew by 12 percent'])).split() == ['Quarterly', 'report', 'Revenue', 'grew', 'by', '12', 'percent']


def pictures_pdf(sizes):
    """A PDF with one picture per page and no text, as Pillow writes it."""
    from PIL import Image
    pictures = [Image.new('RGB', size, (200, 30, 30)) for size in sizes]
    buffer = io.BytesIO()
    pictures[0].save(buffer, 'PDF', save_all=True, append_images=pictures[1:])
    return buffer.getvalue()


def sized(png):
    from PIL import Image
    return 'a picture {}x{}'.format(*Image.open(io.BytesIO(png)).size)


def test_the_pictures_of_a_pdf_are_described_into_its_text_and_tiny_ones_are_left_out():
    text = extract_text('scan.pdf', pictures_pdf([(800, 600), (40, 40)]), sized)
    assert text.strip() == '[Picture: a picture 800x600]'


def test_at_most_ten_pictures_of_a_pdf_are_described_and_none_without_a_describer():
    asked = []
    extract_text('album.pdf', pictures_pdf([(400, 300)] * 12), lambda png: asked.append(png) or 'a red picture')
    assert len(asked) == 10
    assert extract_text('album.pdf', pictures_pdf([(400, 300)] * 2)).strip() == ''
