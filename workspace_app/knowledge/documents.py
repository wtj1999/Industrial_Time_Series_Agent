"""Extract text and split it into overlapping passages for the embedding model."""

from collections.abc import Iterable, Iterator
from io import BytesIO
from pathlib import PurePosixPath
from zipfile import ZipFile

from bs4 import BeautifulSoup

TEXT_SUFFIXES = {'.txt', '.md', '.markdown', '.csv', '.tsv', '.json', '.jsonl', '.yaml', '.yml', '.rst'}
OFFICE_SUFFIXES = {'.docx', '.xlsx', '.pptx'}
SUPPORTED_SUFFIXES = TEXT_SUFFIXES | OFFICE_SUFFIXES | {'.html', '.htm', '.pdf'}
MAX_EXTRACTED_CHARS = 600_000
MAX_EXPANDED_BYTES = 80 * 1024 * 1024
CHUNK_SIZE = 420
CHUNK_OVERLAP = 65


class DocumentError(ValueError):
    pass


def decode_text(data: bytes) -> str:
    try:
        text = data.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = data.decode('gb18030')
    if '\0' in text:
        raise DocumentError('请选择包含可读文本的文件')
    return text


def office_text(suffix: str, source: BytesIO) -> Iterator[str]:
    with ZipFile(source) as archive:
        if sum(entry.file_size for entry in archive.infolist()) > MAX_EXPANDED_BYTES:
            raise DocumentError('Office 文件解压后超过 80 MiB，请拆分后上传')
    source.seek(0)
    if suffix == '.docx':
        from docx import Document
        from docx.oxml.ns import qn
        from docx.text.paragraph import Paragraph

        document = Document(source)
        for paragraph in document.element.body.iter(qn('w:p')):
            yield Paragraph(paragraph, document).text
    elif suffix == '.xlsx':
        from openpyxl import load_workbook

        workbook = load_workbook(source, read_only=True, data_only=True, keep_links=False)
        try:
            for sheet in workbook.worksheets:
                yield f'工作表 {sheet.title}'
                # Derive the extents from actual rows instead of workbook display dimensions.
                sheet.reset_dimensions()
                for row in sheet.values:
                    if any(value is not None for value in row):
                        yield ' | '.join(str(value) if value is not None else '' for value in row)
        finally:
            workbook.close()
    else:
        from pptx import Presentation

        for slide in Presentation(source).slides:
            for shape in slide.shapes:
                if shape.has_text_frame:
                    yield shape.text
                if shape.has_table:
                    for row in shape.table.rows:
                        yield ' | '.join(cell.text for cell in row.cells)


def document_parts(suffix: str, data: bytes) -> Iterable[str]:
    if suffix in TEXT_SUFFIXES:
        yield decode_text(data)
    elif suffix in {'.html', '.htm'}:
        soup = BeautifulSoup(decode_text(data), 'html.parser')
        for element in soup(['script', 'style', 'template', 'noscript']):
            element.decompose()
        yield soup.get_text('\n', strip=True)
    elif suffix == '.pdf':
        from pypdf import PdfReader

        for page in PdfReader(BytesIO(data)).pages:
            yield page.extract_text() or ''
    else:
        yield from office_text(suffix, BytesIO(data))


def document_chunks(filename: str, data: bytes) -> list[str]:
    parts = []
    chars = 0
    try:
        for part in document_parts(PurePosixPath(filename).suffix.lower(), data):
            part = part.replace('\r\n', '\n').replace('\r', '\n').replace('\0', '').strip()
            if not part:
                continue
            chars += len(part) + 1
            if chars > MAX_EXTRACTED_CHARS:
                raise DocumentError('文件提取后的文本过长，请拆分后上传')
            parts.append(part)
    except DocumentError:
        raise
    except Exception as exc:
        raise DocumentError('无法读取文件内容，请确认格式正确且文件未加密') from exc
    if not parts:
        raise DocumentError('未提取到可索引文本，请上传带文本层的文件')

    text = '\n'.join(parts)
    chunks = []
    for start in range(0, len(text), CHUNK_SIZE - CHUNK_OVERLAP):
        chunk = text[start:start + CHUNK_SIZE].strip()
        if chunk:
            chunks.append(chunk)
        if start + CHUNK_SIZE >= len(text):
            break
    return chunks
