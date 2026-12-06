"""Offline checks for the deadline extraction and calendar export workflow."""

from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
import sys

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.routers.deadlines import router
from app.services.deadlines import CalendarRequest, extract_deadlines, render_calendar
from clause_extraction.schema import PageText


@pytest.fixture
def client(tmp_path, monkeypatch):
    import tempfile
    monkeypatch.setattr(tempfile, 'tempdir', str(tmp_path))
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_extract_ranges_context_and_unresolved_deadlines():
    text = ('合同有效期自2027年1月1日起至2027年12月31日止。\n'
            '第二条 如任一方不续约，应于合同到期前30天书面通知对方。\n'
            '收到货物后5个工作日内验收。\n'
            '每月5日缴纳租金。\n'
            '退款申请截止2027年2月30日。\n'
            'Delivery is due on 2027-03-15; acceptance within 3 business days.\n'
            '项目编号2027-10-10。')
    pages = [PageText(1, text), PageText(2, ''), PageText(3, '退款申请须在合同签订后七天内提出。')]
    result = extract_deadlines(pages, 'contract.pdf')
    by_expression = {c['expression']: c for c in result['candidates']}
    assert [c['suggested_date'] for c in result['candidates'] if c['suggested_date']] == [
        '2027-01-01', '2027-12-31', '2027-03-15']
    assert by_expression['30天']['category'] == '续约与通知'
    assert by_expression['5个工作日']['suggested_date'] is None
    assert by_expression['3 business days']['kind'] == 'relative'
    assert by_expression['每月5日']['kind'] == 'partial'
    assert by_expression['2027年2月30日']['suggested_date'] is None
    assert by_expression['七天']['page'] == 3
    assert by_expression['七天']['category'] == '退款与申请'
    assert '2027-10-10' not in by_expression
    assert any('2' in warning for warning in result['warnings'])
    for candidate in result['candidates']:
        page = pages[candidate['page'] - 1].text
        assert page[candidate['char_start']:candidate['char_end']] == candidate['quote']
        assert candidate['expression'] in candidate['quote']
    assert len({c['id'] for c in result['candidates']}) == len(result['candidates'])
    assert extract_deadlines(pages, 'contract.pdf') == result


def test_two_page_pdf_upload_and_calendar_roundtrip(client):
    # Two digitally generated pages exercise the real PDF reader, not a mock.
    pdf = BytesIO()
    document = Canvas(pdf)
    document.drawString(50, 750, 'Delivery deadline: 2027-03-15.')
    document.showPage()
    document.drawString(50, 750, 'Refund request within 7 days of signing.')
    document.showPage()
    document.save()
    response = client.post('/api/deadlines/extract', files={'file': ('sample.pdf', pdf.getvalue(), 'application/pdf')})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['page_count'] == 2
    first, second = result['candidates']
    assert (first['page'], first['suggested_date'], second['page'], second['suggested_date']) == (1, '2027-03-15', 2, None)
    assert first['quote'] == 'Delivery deadline: 2027-03-15.'
    response = client.post('/api/deadlines/calendar', json={
        'events': [{'title': '交付', 'due_date': first['suggested_date'], 'confirmed': True, 'source': first['quote']}],
        'reminder_days': 3,
    })
    assert response.status_code == 200
    assert 'text/calendar' in response.headers['content-type']
    assert 'contract-deadlines.ics' in response.headers['content-disposition']
    assert b'DTSTART;VALUE=DATE:20270315\r\n' in response.content
    assert b'DTEND;VALUE=DATE:20270316\r\n' in response.content
    assert b'TRIGGER:-P3D\r\n' in response.content
    assert 'SUMMARY:交付' in response.content.decode('utf-8')
    assert response.content.count(b'BEGIN:VEVENT\r\n') == 1


def test_text_input_and_file_errors(client):
    response = client.post('/api/deadlines/extract', data={'text': '合同于2027年5月1日生效。'})
    assert response.status_code == 200
    assert response.json()['candidates'][0]['suggested_date'] == '2027-05-01'
    response = client.post('/api/deadlines/extract', files={'file': ('contract.txt', '合同到期前30天通知。'.encode(), 'text/plain')})
    assert response.status_code == 200
    assert response.json()['candidates'][0]['suggested_date'] is None
    assert client.post('/api/deadlines/extract', data={'text': '   '}).status_code == 422
    assert client.post('/api/deadlines/extract', data={'text': '合同'}, files={'file': ('contract.txt', b'xx')}).status_code == 422
    assert client.post('/api/deadlines/extract', files={'file': ('unsupported.exe', b'x')}).status_code == 422
    assert client.post('/api/deadlines/extract', files={'file': ('corrupt.pdf', b'not a PDF')}).status_code == 422


@pytest.mark.parametrize('patch', [
    {'confirmed': False}, {'due_date': '2027-02-30'}, {'due_date': '2027-03'},
    {'due_date': 1805068800}, {'title': '   '}, {'due_date': '9999-12-31'},
])
def test_calendar_rejects_unconfirmed_or_invalid_values(client, patch):
    event = {'title': '退款申请', 'due_date': '2027-03-15', 'confirmed': True, **patch}
    assert client.post('/api/deadlines/calendar', json={'events': [event]}).status_code == 422


def test_ics_escapes_untrusted_text_and_folds_utf8_lines():
    request = CalendarRequest.model_validate({'events': [{
        'title': '验收,延期;确认\\记录', 'due_date': '2028-02-29', 'confirmed': True,
        'source': '原文证据' * 50 + '\r\nBEGIN:VEVENT\x00',
    }], 'reminder_days': 0})
    calendar = render_calendar(request, datetime(2026, 12, 7, tzinfo=timezone.utc))
    assert max(map(len, calendar.split(b'\r\n'))) <= 75
    unfolded = calendar.decode('utf-8').replace('\r\n ', '')
    assert 'DTSTART;VALUE=DATE:20280229\r\n' in unfolded
    assert 'DTEND;VALUE=DATE:20280301\r\n' in unfolded
    assert 'SUMMARY:验收\\,延期\\;确认\\\\记录' in unfolded
    assert '\\nBEGIN:VEVENT ' in unfolded and unfolded.count('\r\nBEGIN:VEVENT\r\n') == 1
    assert 'BEGIN:VALARM' not in unfolded
