"""tools/text/check_movelist.py on synthetic rows, and the committed CSVs without game data."""
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('check_movelist', ROOT / 'tools/text/check_movelist.py')
cm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cm)

TERMS = {'Jack': '잭', 'Knife': '나이프', 'Kick': '킥'}


def row(**kw):
    return {'move_id': 'x-000', 'source_name': 'Jack-Knife Kick 2', 'ko_name': '잭나이프 킥 2', 'input': '6a 73',
            'condition': '', 'condition_ko': '', 'source': 'game', 'state': 'draft', **kw}


class CheckMovelist(unittest.TestCase):
    def test_slug(self):
        self.assertEqual(cm.slug('B.M.'), 'bm')

    def test_game(self):
        self.assertEqual(cm.check_game('x', [row()], [b'\x6a\x73']), [])
        self.assertEqual(len(cm.check_game('x', [row()], [b'\x6a\x72'])), 1)
        self.assertEqual(len(cm.check_game('x', [row()], [b'\x6a\x73', b'\x72'])), 1)
        self.assertEqual(len(cm.check_game('x', [row(move_id='x-001')], [b'\x6a\x73'])), 1)

    def test_text(self):
        self.assertEqual(cm.check_text([row()], TERMS, {}), [])
        for bad in ({'ko_name': '잭 나이프 킥 2'}, {'source_name': 'Jab'}, {'condition': 'close range'},
                    {'source': 'web'}, {'state': ''}):
            self.assertEqual(len(cm.check_text([row(**bad)], TERMS, {})), 1, bad)

    def test_same_condition_same_korean(self):
        rows = [row(condition='close range', condition_ko=k) for k in ('근접', '가까이')]
        self.assertEqual(len(cm.check_text(rows, TERMS, {})), 1)

    def test_render(self):
        render = cm.styled_renderer(str(ROOT / 'data/styles/movename.toml'))
        errors, widest, tiles = cm.check_render([row()], render)
        self.assertEqual(errors, [])
        self.assertTrue(0 < widest <= cm.NAME_CELLS and tiles > 0)
        self.assertEqual(len(cm.check_render([row(ko_name='킥' * 40)], render)[0]), 1)      # too wide
        self.assertEqual(len(cm.check_render([row(ko_name='\U0001F600')], render)[0]), 1)   # no glyph

    def test_committed_text(self):
        terms, conditions = cm.read_terms(ROOT / 'text/movelist_terms.csv'), {}
        files = sorted((ROOT / 'text/movelist').glob('*.csv'))
        self.assertEqual(len(files), 22)
        for f in files:
            self.assertEqual(cm.check_text(cm.read_csv(f, cm.FIELDS), terms, conditions), [], f.name)

    def test_japanese_terms_follow_pronunciation(self):
        terms = cm.read_terms(ROOT / 'text/movelist_terms.csv')
        for term, ko in {'Kage': '카게', 'Toukyaku': '토캬쿠', 'Choushitai': '초시타이', 'Chuusui': '추스이',
                         'Kenhaisui': '켄하이스이', 'Chisentai': '치센타이', 'Hashitsutai': '하시츠타이',
                         'Gekihousui': '게키호스이', 'Kumachan': '쿠마짱'}.items():
            self.assertEqual(terms[term], ko)


if __name__ == '__main__':
    unittest.main()
