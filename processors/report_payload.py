"""
Serialize a report for the report page (docs/report.js)

Two sizes: the core payload always fits in the notification link (FCM allows ~4KB per message),
the full payload carries everything and is stored as JSON (notifications.report_publisher).
"""

from typing import Dict, List

MAX_ERROR_LENGTH = 80
MAX_CORE_FLAGS = 12


def build_rows(report: Dict) -> List[List]:
    """One row per ticker: [ticker, price, previous_close, change, change_percent, volume, error]"""
    rows = []
    for ticker, data in (report.get('stock_data') or {}).items():
        error = str(data['error'])[:MAX_ERROR_LENGTH] if data.get('error') else None
        rows.append([
            ticker, data.get('price'), data.get('previous_close'), data.get('change'),
            data.get('change_percent'), data.get('volume'), error,
        ])
    return rows


def build_core_payload(report: Dict) -> Dict:
    """Price table and signals only (v1)"""
    return {
        'v': 1,
        't': report.get('timestamp', ''),
        's': build_rows(report),
        'g': (report.get('flags') or [])[:MAX_CORE_FLAGS],
    }


def build_full_payload(report: Dict) -> Dict:
    """Everything the page can show (v2)"""
    return {
        'v': 2,
        't': report.get('timestamp', ''),
        's': build_rows(report),
        'g': report.get('flags') or [],
        'details': report.get('details') or {},
        'news': report.get('news') or {},
        'filings': report.get('filings') or {},
        'comparison': report.get('comparison') or {},
        'tags': report.get('tags') or {},
        'analyst': report.get('analyst') or {},
        'consensus': report.get('consensus') or {},
        'analyst_articles': report.get('analyst_articles') or {},
        'key_points': report.get('key_points') or {},
        'headlines': report.get('headlines') or [],
        'institutional': report.get('institutional') or {},
        'policy': report.get('policy') or [],
        'calendar': report.get('calendar') or [],
        'valuation': report.get('valuation') or {},
        'portfolio': report.get('portfolio_public'),   # 공개 저장소용: 금액 없는 버전
        'checklist': report.get('checklist') or {},
        'earnings_history': report.get('earnings_history') or {},
        'insiders': report.get('insiders') or {},
        'dilution': report.get('dilution') or {},
        'options': report.get('options') or {},
        'signals': report.get('signals') or {},
        'risk': report.get('risk') or {},
        'opinions': report.get('opinions') or {},
        'data_quality': report.get('data_quality') or {},
        'valuation_history': report.get('valuation_history') or {},
        'digests': report.get('digests') or {},
    }
