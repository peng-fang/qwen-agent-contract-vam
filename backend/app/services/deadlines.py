"""Extract date candidates with page evidence and export user-confirmed calendar events.

This is intentionally conservative: a date mentioned in a contract is not proof
that it is a deadline or that an obligation applies. Relative/partial dates are
never assigned an inferred calendar date.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from clause_extraction.schema import PageText


_CATEGORIES = (
    ('续约与通知', r'自动续|续约|续租|续费|续订|不续|通知|告知|renew|notice'),
    ('退款与申请', r'退款|退费|退还|退款申请|申领|索赔|refund|reimburse|claim'),
    ('交付与验收', r'交付|交货|收货|验收|交接|完工|交房|delivery|deliver|acceptance|handover'),
    ('解除与终止', r'解除|终止|解约|撤销|取消|退租|terminat|cancel|withdraw'),
    ('履约与提交', r'履行|履约|提交|提供|整改|补正|维修|报修|提交材料|submit|perform|repair|cure'),
    ('付款与缴费', r'付款|支付|缴纳|缴费|交款|租金|尾款|deposit|payment|payable|pay\b'),
    ('合同有效期', r'合同期限|服务期限|有效期|到期|期满|届满|租期|起止|生效|签订|签约|合同期|服务期|有效至|expiration|expir|effective|term\b'),
)
_CATEGORY_PATTERNS = [(label, re.compile(pattern, re.I)) for label, pattern in _CATEGORIES]
_NUMBER = r'(?:[0-9]{1,4}|[零〇一二两三四五六七八九十百千]+)'
_EXACT = re.compile(
    r'(?<![\d])(?P<year>\d{4})\s*(?:年\s*(?P<cm>\d{1,2})\s*月\s*(?P<cd>\d{1,2})\s*[日号]'
    r'|(?P<sep>[-/.])(?P<m>\d{1,2})(?P=sep)(?P<d>\d{1,2})(?!\d))'
)
_PARTIAL = re.compile(
    rf'(?:每月\s*{_NUMBER}\s*[日号]|(?:每年\s*)?(?<!\d)\d{{1,2}}\s*月\s*\d{{1,2}}\s*[日号]'
    r'|(?<!\d)\d{4}\s*年(?:\s*\d{1,2}\s*月)?)'
)
_RELATIVE = re.compile(
    rf'(?:(?<!\d){_NUMBER}\s*(?:个\s*)?(?:工作日|自然日|日历日|天|日|周|星期|月|年|小时)'
    r'|\b\d{1,4}\s+(?:(?:business|calendar|working)\s+)?(?:days?|weeks?|months?|years?|hours?)\b)', re.I
)
_TIME_EXPRESSION = re.compile(
    rf'(?P<exact>{_EXACT.pattern})|(?P<partial>{_PARTIAL.pattern})|(?P<relative>{_RELATIVE.pattern})', re.I
)
_SENTENCE_BOUNDARY = re.compile(r'[。！？；;!?]+|\.(?!\d)|(?<!\d)\.|\n{2,}')
_MAX_CANDIDATES = 200


def _sentences(text: str):
    """Preserve source offsets and decimal/date dots; allow wrapped PDF lines."""
    start = 0
    for boundary in _SENTENCE_BOUNDARY.finditer(text):
        yield start, text[start:boundary.end()]
        start = boundary.end()
    if start < len(text):
        yield start, text[start:]


def _local_category(text: str, start: int, end: int, kind: str) -> str | None:
    """Use nearby actions, preferring a specific action over a relative anchor."""
    left, right = max(0, start - 120), min(len(text), end + 120)
    def distance(match: re.Match[str]) -> int:
        return max(0, start - match.end(), match.start() - end)

    hits = [(distance(match), sequence, label)
            for sequence, (label, pattern) in enumerate(_CATEGORY_PATTERNS)
            for match in pattern.finditer(text, left, right)]
    if kind == 'relative':
        # In “expiry minus 30 days, notify” or “7 days after signing, apply
        # for refund”, expiry/signing is the anchor, not the required action.
        specific = [item for item in hits if item[2] != '合同有效期' and item[0] <= 40]
        if specific:
            return min(specific)[2]
    nearest = min(hits, default=None)
    return nearest[2] if nearest and nearest[0] <= 120 else None


def _parse_exact(match: re.Match[str]) -> str | None:
    try:
        value = date(int(match['year']), int(match['cm'] or match['m']), int(match['cd'] or match['d']))
    except ValueError:
        return None
    # The all-day event end must also be representable.
    return value.isoformat() if date(1900, 1, 1) <= value < date(9999, 12, 31) else None


def extract_deadlines(pages: list[PageText], filename: str) -> dict:
    fingerprint = sha256(filename.encode('utf-8'))
    for page in pages:
        fingerprint.update(f'\0{page.page}\0'.encode('utf-8'))
        fingerprint.update(page.text.encode('utf-8', errors='replace'))
    document_id = fingerprint.hexdigest()[:16]
    candidates: list[dict] = []
    warnings: list[str] = []
    empty_pages = [p.page for p in pages if not p.text.strip()]
    if empty_pages:
        shown = '、'.join(map(str, empty_pages[:20]))
        suffix = '等' if len(empty_pages) > 20 else ''
        warnings.append(f'第 {shown} 页{suffix}没有可提取文本；扫描件需要 OCR 或人工查看。')

    for page in pages:
        for segment_start, sentence in _sentences(page.text):
            for match in _TIME_EXPRESSION.finditer(sentence):
                kind = 'exact' if match['exact'] else 'partial' if match['partial'] else 'relative'
                start, end = match.span()
                category = _local_category(sentence, start, end, kind)
                if not category:
                    continue
                if len(candidates) >= _MAX_CANDIDATES:
                    warnings.append(f'候选超过 {_MAX_CANDIDATES} 条，仅返回前 {_MAX_CANDIDATES} 条；请拆分材料继续核对。')
                    return {'filename': filename, 'page_count': len(pages), 'candidates': candidates, 'warnings': warnings}
                # Exact source slice, including the date and surrounding action.
                quote_start = segment_start + max(0, start - 180)
                quote_end = segment_start + min(len(sentence), end + 180)
                expression = match.group()
                suggested = _parse_exact(match) if kind == 'exact' else None
                note = {
                    'exact': '原文出现该日期，请确认它是实际需要记录的时间节点。' if suggested else '原文日期无效或超出支持范围，请核对。',
                    'partial': '缺少完整年月日或属于周期约定，请确认具体日期；不会自动生成重复事件。',
                    'relative': '相对期限需结合触发事件和起算规则确认；不自动推算工作日或日历日。',
                }[kind]
                candidates.append({
                    'id': f'{document_id}-p{page.page}-{segment_start + start}-{segment_start + end}',
                    'category': category, 'expression': expression, 'kind': kind,
                    'suggested_date': suggested, 'note': note,
                    'page': page.page, 'char_start': quote_start, 'char_end': quote_end,
                    'quote': page.text[quote_start:quote_end],
                })
    return {'filename': filename, 'page_count': len(pages), 'candidates': candidates, 'warnings': warnings}


class CalendarEvent(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    due_date: date
    confirmed: Literal[True]
    source: str = Field(default='', max_length=1000)

    @field_validator('title')
    @classmethod
    def nonblank_title(cls, value: str) -> str:
        if not value.strip():
            raise ValueError('请输入事件名称')
        return value.strip()

    @field_validator('due_date')
    @classmethod
    def valid_date(cls, value: date) -> date:
        if not date(1900, 1, 1) <= value < date(9999, 12, 31):
            raise ValueError('日期必须在 1900-01-01 至 9999-12-30 之间')
        return value

    @field_validator('due_date', mode='before')
    @classmethod
    def date_input(cls, value: object) -> object:
        if isinstance(value, date) and not isinstance(value, datetime):
            return value
        if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
            raise ValueError('日期须使用 YYYY-MM-DD 格式')
        return value


class CalendarRequest(BaseModel):
    events: list[CalendarEvent] = Field(min_length=1, max_length=_MAX_CANDIDATES)
    reminder_days: Literal[0, 1, 3, 7] = 3


def _escape(value: str) -> str:
    value = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', ' ', value)
    return value.replace('\\', '\\\\').replace('\r\n', '\n').replace('\r', '\n').replace('\n', '\\n').replace(';', '\\;').replace(',', '\\,')


def _fold(line: str) -> str:
    """Fold RFC 5545 content lines without splitting multibyte UTF-8 characters."""
    parts: list[str] = []
    current = ''
    size = 0
    for char in line:
        width = len(char.encode('utf-8'))
        if size + width > 75:
            parts.append(current)
            current, size = ' ', 1
        current += char
        size += width
    parts.append(current)
    return '\r\n'.join(parts)


def render_calendar(request: CalendarRequest, now: datetime | None = None) -> bytes:
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Before You Sign//Contract Deadlines//ZH', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH']
    for index, event in enumerate(request.events):
        uid = sha256(f'{event.title}\0{event.due_date.isoformat()}\0{event.source}\0{index}'.encode('utf-8')).hexdigest()
        lines.extend([
            'BEGIN:VEVENT', f'UID:{uid}@before-you-sign.local', f'DTSTAMP:{stamp}',
            f'DTSTART;VALUE=DATE:{event.due_date:%Y%m%d}',
            f'DTEND;VALUE=DATE:{event.due_date + timedelta(days=1):%Y%m%d}',
            f'SUMMARY:{_escape(event.title)}',
            f'DESCRIPTION:{_escape(event.source)}',
        ])
        if request.reminder_days:
            lines.extend(['BEGIN:VALARM', f'TRIGGER:-P{request.reminder_days}D', 'ACTION:DISPLAY', f'DESCRIPTION:{_escape(event.title)}', 'END:VALARM'])
        lines.append('END:VEVENT')
    lines.append('END:VCALENDAR')
    return ('\r\n'.join(_fold(line) for line in lines) + '\r\n').encode('utf-8')
