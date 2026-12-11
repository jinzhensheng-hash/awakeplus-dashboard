import importlib.util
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


if __name__ == '__main__':
    unittest.main()
