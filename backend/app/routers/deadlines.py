"""Independent deadline planning endpoints; uploaded files are temporary."""

from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response

from app.services.deadlines import CalendarRequest, extract_deadlines, render_calendar
from clause_extraction.pdf_reader import DocumentReadError, read_pages
from clause_extraction.schema import PageText

router = APIRouter(prefix='/api/deadlines', tags=['deadlines'])
_MAX_UPLOAD_BYTES = 10 * 1024 * 1024
_MAX_TEXT_CHARS = 500_000


@router.post('/extract')
def extract(file: UploadFile | None = File(None), text: str = Form('')) -> dict:
    if bool(file) == bool(text.strip()):
        raise HTTPException(422, '请上传一份合同或粘贴一段原文（二选一）')
    if file is None:
        if len(text) > _MAX_TEXT_CHARS:
            raise HTTPException(422, '原文过长，请分段提取')
        return extract_deadlines([PageText(1, text)], '粘贴的合同原文')

    filename = Path((file.filename or '').replace('\\', '/')).name
    suffix = Path(filename).suffix.lower()
    if suffix not in {'.pdf', '.txt', '.md'}:
        raise HTTPException(422, '请选择 PDF、TXT 或 MD 文件')
    content = file.file.read(_MAX_UPLOAD_BYTES + 1)
    if len(content) > _MAX_UPLOAD_BYTES:
        raise HTTPException(413, '文件不能超过 10 MB')
    try:
        with TemporaryDirectory() as folder:
            path = Path(folder) / ('contract' + suffix)
            path.write_bytes(content)
            pages = read_pages(str(path))
    except DocumentReadError as exc:
        raise HTTPException(422, str(exc)) from None
    if sum(len(p.text) for p in pages) > _MAX_TEXT_CHARS:
        raise HTTPException(422, '合同文本过长，请拆分后提取')
    return extract_deadlines(pages, filename)


@router.post('/calendar')
def calendar(request: CalendarRequest) -> Response:
    return Response(render_calendar(request), media_type='text/calendar; charset=utf-8',
                    headers={'Content-Disposition': 'attachment; filename="contract-deadlines.ics"',
                             'Cache-Control': 'no-store'})
