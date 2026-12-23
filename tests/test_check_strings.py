"""tools/text/check_strings.py: synthetic text/ trees (no game data) plus the committed one."""
import csv
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location('check_strings', ROOT / 'tools/text/check_strings.py')
cs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cs)

CATALOG = ['block_id', 'screen', 'catalog_state']
TERM = dict(term_id='C01', source='AKIRA', ko='아키라', category='character', status='draft', alt='', basis='b', note='')
ROW = dict(block_id='G-1-0', map='1:8', source_text='AKIRA', ko='아키라', state='draft', max_cells='10', lines='1',
           rows='2', orig='10x2', zoom='1', style='records_item', note='')


class CheckTests(unittest.TestCase):
    def run_check(self, rows, terms=(TERM,), catalog=(('G-1-0', 'a', 'found'),), name='a'):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / 'text/strings').mkdir(parents=True)
            for path, header, data in (('glossary.csv', cs.GLOSSARY, terms), (f'strings/{name}.csv', cs.STRINGS, rows),
                                       ('catalog.csv', CATALOG, [dict(zip(CATALOG, c)) for c in catalog])):
                with open(root / 'text' / path, 'w', encoding='utf-8', newline='') as f:
                    w = csv.DictWriter(f, header)
                    w.writeheader()
                    w.writerows(data)
            return cs.check(root)[0]

    def assertError(self, text, *args, **kw):
        errors = self.run_check(*args, **kw)
        self.assertTrue(any(text in e for e in errors), errors)

    def test_valid_tree(self):
        self.assertEqual(self.run_check([ROW]), [])

    def test_glossary_mismatch(self):
        self.assertError("term 'akira' must be", [ROW | {'ko': '아끼라'}])

    def test_longest_term_wins(self):
        terms = [TERM, TERM | {'term_id': 'C02', 'source': 'KIDS AKIRA', 'ko': '꼬마'}]
        self.assertEqual(self.run_check([ROW | {'source_text': 'kids AKIRA', 'ko': '꼬마'}], terms), [])

    def test_duplicate_term(self):
        self.assertError('listed twice', [ROW], [TERM, TERM | {'term_id': 'C02', 'source': 'Akira'}])

    def test_same_source_same_ko(self):
        rows = [ROW | {'source_text': 'EXIT', 'ko': '종료'}, ROW | {'map': '1:9', 'source_text': 'Exit', 'ko': '끝'}]
        self.assertError('elsewhere', rows)

    def test_latin_left_over(self):
        self.assertError("untranslated 'MODE'", [ROW | {'source_text': '1P MODE', 'ko': '1P MODE'}])
        self.assertEqual(self.run_check([ROW | {'source_text': '1P TEAM', 'ko': '1P 팀'}]), [])

    def test_too_wide(self):
        self.assertError('limit 8x2', [ROW | {'max_cells': '8'}])     # 72 dots = 9 cells

    def test_zoom_halves_the_cells(self):
        self.assertEqual(self.run_check([ROW | {'max_cells': '5', 'zoom': '2'}]), [])

    def test_too_high(self):
        self.assertError('limit 10x1', [ROW | {'rows': '1'}])

    def test_too_many_lines(self):
        self.assertError('2 lines, limit 1', [ROW | {'ko': '아키라\\n아키라'}])

    def test_limit_above_original_needs_note(self):
        row = ROW | {'orig': '10x1'}
        self.assertError('LAYOUT', [row])
        self.assertEqual(self.run_check([row | {'note': 'LAYOUT: x'}]), [])

    def test_missing_glyph(self):
        self.assertError('U+1F600', [ROW | {'source_text': 'x', 'ko': '\U0001F600'}])

    def test_keep_row(self):
        keep = ROW | {'source_text': '0-9', 'ko': '0-9', 'style': 'keep', 'max_cells': '', 'orig': ''}
        self.assertEqual(self.run_check([keep]), [])
        self.assertError('keep row', [keep | {'ko': '영'}])

    def test_coverage(self):
        self.assertError('no strings row', [ROW], catalog=(('G-1-0', 'a', 'found'), ('G-1-9', 'a', 'found')))
        self.assertError('not a translatable', [ROW], catalog=(('G-1-0', 'a', 'excluded'),))
        self.assertError('catalog screens', [ROW], catalog=(('G-1-0', 'b|c', 'found'),))
        self.assertEqual(self.run_check([ROW], catalog=(('G-1-0', 'b|a', 'found'), ('G-ML-00', 'm', 'found'))), [])


class CommittedTests(unittest.TestCase):
    def test_cli_on_repo(self):
        r = subprocess.run([sys.executable, ROOT / 'tools/text/check_strings.py'], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_cli_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as d:
            text = Path(d) / 'text'
            text.mkdir()
            (text / 'glossary.csv').write_text('wrong\n')
            (text / 'catalog.csv').write_text('block_id,screen,catalog_state\n')
            r = subprocess.run([sys.executable, ROOT / 'tools/text/check_strings.py', '--root', d], capture_output=True)
            self.assertEqual(r.returncode, 1)


if __name__ == '__main__':
    unittest.main()
