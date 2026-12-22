import csv
import importlib.util
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('collector', Path(__file__).parents[1] / 'scripts/awakeplus_collect.py')
c = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = c
spec.loader.exec_module(c)


class CollectorTests(unittest.TestCase):
    def test_summary_and_detail_conflict(self):
        html = '''<h1>52주 신고가 돌파종목(2026년 12월 11일)</h1>
        <b>✅ 항공</b><br>[+11.5%/ 193억] 제주항공(52주)<br>
        [+4.8%/ 37억] 진에어(52주)<br><b>✅ 제주항공(+11.5%)</b><br>
        거래대금 : 1.9조<br>📊 투자포인트<br>- 실적 개선<br>📊 최근실적<br>2026.3Q 100억/ 10억/ 5억'''
        rows, meta = c.parse_newhigh_detail(html, 'sin', '/658', 'now')
        self.assertEqual(meta['date'], '2026-12-11')
        self.assertEqual([r['stock'] for r in rows], ['제주항공', '진에어'])
        self.assertEqual(rows[0]['trading_value'], '193억')
        self.assertIn('1.9조', rows[0]['data_warning'])
        self.assertEqual(rows[0]['investment_point'], '실적 개선')

    def test_csv_preserves_history_and_optional_warning(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'data.csv'
            c.append_unique_csv(path, [{'date': 'old', 'stock': 'A'}], ['date', 'stock'])
            c.append_unique_csv(path, [{'date': 'new', 'stock': 'B', 'data_warning': 'conflict'}], ['date', 'stock'])
            self.assertEqual(len(c.read_csv_rows(path)), 2)

    def test_empty_detail_fails_before_dashboard_publish(self):
        with tempfile.TemporaryDirectory() as directory:
            def fetch(url):
                if url == c.SOURCES['todaytop15']:
                    return '<h1>2026-12-11 15:32 기준</h1><div>Example</div><div>+5%</div>'
                if url == c.SOURCES['sin']:
                    return '<a href="/board/sin/658">신고가 2026-12-11</a>'
                return '<p>로그인이 필요합니다</p>'
            with patch.object(c, 'fetch', side_effect=fetch), patch.object(c.time, 'sleep'), patch.object(c, 'write_dashboard_data') as publish:
                with self.assertRaises(RuntimeError):
                    c.collect(Path(directory), 3)
                publish.assert_not_called()


    def test_csv_is_sorted_by_date_ascending_after_backfill(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'newhigh.csv'
            c.append_unique_csv(path, [{'date': '2026-12-18', 'stock': 'B'}], ['date', 'stock', 'source'])
            c.append_unique_csv(path, [{'date': '2026-12-16', 'stock': 'A'}], ['date', 'stock', 'source'])
            c.append_unique_csv(path, [{'date': '2026-12-17', 'stock': 'C'}], ['date', 'stock', 'source'])
            with path.open('r', encoding='utf-8-sig', newline='') as f:
                dates = [row['date'] for row in csv.DictReader(f)]
            self.assertEqual(dates, ['2026-12-16', '2026-12-17', '2026-12-18'])

    def test_write_dashboard_data_writes_recent_and_full_json_without_inline_html(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for folder in ['awakeplus/data', 'data', 'dashboard']:
                (root / folder).mkdir(parents=True)
            (root / 'dashboard' / 'dashboard.html').write_text(
                '<!doctype html><script>\nwindow.awakeplusData = {"old": true};\n</script>\n<script>app()</script>',
                encoding='utf-8',
            )
            today_fields = ['date', 'time', 'rank', 'stock', 'theme', 'change_pct', 'source']
            newhigh_fields = ['date', 'time', 'stock', 'category', 'newhigh_type', 'change_pct', 'source', 'detail_url']
            today_rows = [
                {'date': '2026-06-01', 'time': '', 'rank': '1', 'stock': 'Old', 'theme': '반도체', 'change_pct': '5', 'source': 'todaytop15'},
                {'date': '2026-12-18', 'time': '', 'rank': '1', 'stock': 'Recent', 'theme': '반도체', 'change_pct': '8', 'source': 'todaytop15'},
            ]
            newhigh_rows = [
                {'date': '2026-06-01', 'time': '', 'stock': 'OldHigh', 'category': '조선', 'newhigh_type': '신규', 'change_pct': '9', 'source': 'sin', 'detail_url': 'u1'},
                {'date': '2026-12-16', 'time': '', 'stock': 'MidHigh', 'category': '조선', 'newhigh_type': '', 'change_pct': '7', 'source': 'sin', 'detail_url': 'u2'},
                {'date': '2026-12-18', 'time': '', 'stock': 'RecentHigh', 'category': '조선', 'newhigh_type': '신규', 'change_pct': '6', 'source': 'sin', 'detail_url': 'u3'},
            ]
            for name, rows, fields in [
                ('todaytop15.csv', today_rows, today_fields),
                ('newhigh.csv', newhigh_rows, newhigh_fields),
                ('posts.csv', [{'source': 'sin', 'date': '2026-12-18', 'url': 'u3'}], ['source', 'date', 'url']),
            ]:
                with (root / 'awakeplus' / 'data' / name).open('w', encoding='utf-8-sig', newline='') as f:
                    writer = csv.DictWriter(f, fieldnames=fields)
                    writer.writeheader()
                    writer.writerows(rows)
            snapshot = {'generated_at': 'now', 'source': 'test', 'items': [{'name': 'KOSPI', 'symbol': '^KS11', 'value': 1}], 'errors': []}
            naver_codes = {'Old': '111111', 'Recent': '222222', 'OldHigh': '333333', 'MidHigh': '444444', 'RecentHigh': '555555'}
            with patch.object(c, 'fetch_market_snapshot', return_value=snapshot), patch.object(c, 'fetch_naver_stock_codes', return_value=naver_codes):
                c.write_dashboard_data(root)

            full = json.loads((root / 'data' / 'awakeplus_data.json').read_text(encoding='utf-8'))
            recent = json.loads((root / 'data' / 'awakeplus_recent.json').read_text(encoding='utf-8'))
            self.assertEqual(full['summary']['scope'], 'all')
            self.assertEqual(len(full['todaytop15']), 2)
            self.assertEqual(len(full['newhigh']), 3)
            self.assertEqual(full['stock_codes'], naver_codes)
            self.assertEqual(recent['stock_codes'], {'MidHigh': '444444', 'Recent': '222222', 'RecentHigh': '555555'})
            self.assertEqual(recent['summary']['scope'], 'recent')
            self.assertEqual(recent['summary']['range_end'], '2026-12-18')
            self.assertEqual(recent['summary']['range_start'], '2026-12-16')
            self.assertEqual([row['date'] for row in recent['todaytop15']], ['2026-12-18'])
            self.assertEqual([row['date'] for row in recent['newhigh']], ['2026-12-18', '2026-12-16'])
            self.assertEqual(recent['market_snapshot'], snapshot)
            self.assertIn('window.awakeplusData =', (root / 'data' / 'awakeplus_data.js').read_text(encoding='utf-8'))
            cache = json.loads((root / 'data' / 'stock_codes.json').read_text(encoding='utf-8'))
            self.assertEqual(cache['Recent'], '222222')

            html_text = (root / 'dashboard' / 'dashboard.html').read_text(encoding='utf-8')
            self.assertNotIn('window.awakeplusData =', html_text)
            self.assertIn('<script>app()</script>', html_text)

    def test_sync_bundled_stock_code_map_adds_missing_names_sorted(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'dashboard').mkdir()
            dashboard = root / 'dashboard' / 'dashboard.html'
            dashboard.write_text(
                '<script>\n    const STOCK_CODE_MAP = {\n      "가나": "111111",\n      "다라": "222222"\n    };\n</script>',
                encoding='utf-8',
            )
            c.sync_bundled_stock_code_map(root, {'가나': '111111', '다라': '222222', '나다': '333333'})
            html_text = dashboard.read_text(encoding='utf-8')
            keys = re.findall(r'"([^"]+)": "[0-9A-Z]{6}"', html_text)
            self.assertEqual(keys, ['가나', '나다', '다라'])
            self.assertIn('"나다": "333333"', html_text)
            c.sync_bundled_stock_code_map(root, {'가나': '111111', '다라': '222222', '나다': '333333'})
            self.assertEqual(dashboard.read_text(encoding='utf-8'), html_text)

    def test_recent_payload_keeps_only_recent_days(self):
        payload = {
            'generated_at': '2026-12-19 00:00:00',
            'todaytop15': [
                {'date': '2026-09-19', 'stock': 'Edge', 'rank': '1', 'change_pct': '1'},
                {'date': '2026-09-21', 'stock': 'Inside', 'rank': '1', 'change_pct': '2'},
                {'date': '2026-12-18', 'stock': 'Latest', 'rank': '1', 'change_pct': '3'},
            ],
            'newhigh': [
                {'date': '2026-06-01', 'stock': 'Old', 'change_pct': '1', 'source': 'sin'},
                {'date': '2026-12-18', 'stock': 'Recent', 'change_pct': '2', 'source': 'sin'},
            ],
            'posts': [{'date': '2026-06-01', 'url': 'a'}, {'date': '2026-12-18', 'url': 'b'}],
            'market_snapshot': {'items': []},
            'summary': {'todaytop15_count': 3, 'newhigh_count': 2},
        }
        recent = c.build_recent_payload(payload, 90)
        self.assertEqual([row['stock'] for row in recent['todaytop15']], ['Inside', 'Latest'])
        self.assertEqual([row['stock'] for row in recent['newhigh']], ['Recent'])
        self.assertEqual([post['url'] for post in recent['posts']], ['b'])
        self.assertEqual(recent['summary']['full_range_start'], '2026-06-01')
        self.assertEqual(recent['summary']['full_range_end'], '2026-12-18')
        self.assertEqual(recent['summary']['full_todaytop15_count'], 3)

    def test_dashboard_html_loads_external_recent_json(self):
        root = Path(__file__).parents[1]
        dashboard = root / 'dashboard' / 'dashboard.html'
        html_text = dashboard.read_text(encoding='utf-8')
        self.assertLess(dashboard.stat().st_size, 400_000)
        self.assertNotIn('window.awakeplusData = {', html_text)
        self.assertIn('../data/awakeplus_recent.json', html_text)
        self.assertIn('../data/awakeplus_data.json', html_text)
        self.assertIn('id="loadFullPeriod"', html_text)
        self.assertIn('fetch(', html_text)
        self.assertIn('referrerpolicy="no-referrer"', html_text)
        self.assertIn('payloadStockCodes', html_text)
        self.assertIn('chartFallbackBlock', html_text)

    def test_bundled_stock_code_map_covers_all_data_stocks(self):
        root = Path(__file__).parents[1]
        html_text = (root / 'dashboard' / 'dashboard.html').read_text(encoding='utf-8')
        start = html_text.index('const STOCK_CODE_MAP = {')
        end = html_text.index('};', start)
        block = html_text[start:end]
        code_map = {}
        for match in re.finditer(r'"((?:[^"\\]|\\.)*)"\s*:\s*"([0-9A-Z]{6})"', block):
            key = match.group(1)
            if '\\u' in key:
                key = json.loads('"' + key + '"')
            code_map[key] = match.group(2)
        data = json.loads((root / 'data' / 'awakeplus_data.json').read_text(encoding='utf-8'))
        names = {row['stock'] for row in [*data['todaytop15'], *data['newhigh']] if row.get('stock')}
        missing = sorted(name for name in names if name not in code_map)
        self.assertEqual(missing, [])
        self.assertEqual(code_map['안랩'], '053800')
        self.assertEqual(code_map['오르비텍'], '046120')
        self.assertEqual(code_map['삼성E&A'], '028050')
        self.assertEqual(code_map['레몬헬스케어'], '365660')

    def test_fetch_naver_stock_codes_reads_all_pages(self):
        def fake_fetch(url, timeout=25, extra_headers=None):
            if url.endswith('/KOSPI?page=1&pageSize=100'):
                return json.dumps({'totalCount': 101, 'stocks': [{'stockName': f'K{i}', 'itemCode': f'{i:06d}'} for i in range(100)]})
            if url.endswith('/KOSPI?page=2&pageSize=100'):
                return json.dumps({'totalCount': 101, 'stocks': [{'stockName': 'K100', 'itemCode': '000100'}]})
            if url.endswith('/KOSDAQ?page=1&pageSize=100'):
                return json.dumps({'totalCount': 1, 'stocks': [{'stockName': '안랩', 'itemCode': '053800'}]})
            raise AssertionError(url)
        with patch.object(c, 'fetch', side_effect=fake_fetch), patch.object(c.time, 'sleep'):
            codes = c.fetch_naver_stock_codes()
        self.assertEqual(len(codes), 102)
        self.assertEqual(codes['K100'], '000100')
        self.assertEqual(codes['안랩'], '053800')

    def test_resolve_stock_codes_uses_cache_overrides_and_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'data').mkdir()
            (root / 'data' / 'stock_codes.json').write_text(
                json.dumps({'안랩': '053800', '벡트': '999999', '예전종목': '123456'}, ensure_ascii=False), encoding='utf-8'
            )
            with patch.object(c, 'fetch_naver_stock_codes', return_value={'안랩': '053800', '오르비텍': '045340', '새종목': '654321'}):
                codes = c.resolve_stock_codes(root, ['안랩', '오르비텍', '벡트', '새종목', '없는종목'])
            self.assertEqual(codes, {'벡트': '457600', '새종목': '654321', '안랩': '053800', '오르비텍': '045340'})
            cache = json.loads((root / 'data' / 'stock_codes.json').read_text(encoding='utf-8'))
            self.assertEqual(cache['오르비텍'], '045340')
            self.assertEqual(cache['예전종목'], '123456')
            with patch.object(c, 'fetch_naver_stock_codes', side_effect=RuntimeError('blocked')):
                offline = c.resolve_stock_codes(root, ['안랩', '오르비텍', '탑코미디어'])
            self.assertEqual(offline, {'안랩': '053800', '오르비텍': '045340', '탑코미디어': '134580'})


    def test_select_links_with_backfill_adds_missed_recent_post(self):
        links = [
            c.Link('https://www.awakeplus.co.kr/board/sin/662', '2026-12-18 15:47:18 신고가 종목 정리(2026년 12월 18일)'),
            c.Link('https://www.awakeplus.co.kr/board/sin/661', '2026-12-17 15:47:20 신고가 종목 정리(2026년 12월 17일)'),
            c.Link('https://www.awakeplus.co.kr/board/sin/660', '2026-12-16 15:46:44 신고가 종목 정리(2026년 12월 16일)'),
            c.Link('https://www.awakeplus.co.kr/board/sin/659', '2026-12-15 15:48:32 신고가 종목 정리(2026년 12월 15일)'),
            c.Link('https://www.awakeplus.co.kr/board/sin/600', '2026-11-01 15:48:32 신고가 종목 정리(2026년 11월 1일)'),
        ]
        selected = c.select_links_with_backfill(links, 2, {'2026-12-15', '2026-12-17', '2026-12-18'})
        self.assertEqual([link.href.rsplit('/', 1)[-1] for link in selected], ['662', '661', '660'])
        # Already collected dates stay out of the backfill set.
        selected_known = c.select_links_with_backfill(links, 2, {'2026-12-15', '2026-12-16', '2026-12-17', '2026-12-18'})
        self.assertEqual([link.href.rsplit('/', 1)[-1] for link in selected_known], ['662', '661'])


if __name__ == '__main__':
    unittest.main()
