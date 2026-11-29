import unittest
from unittest import mock
from dd_research_runtime import auto_research as ar

ABSTRACT = {'Depression': [0], 'is': [1], 'understood': [2], 'through': [3], 'local': [4], 'idioms': [5], 'of': [6], 'distress.': [7], 'More': [8], 'text': [9], 'here.': [10]}
WORKS = {'results': [{'id': 'W1', 'title': 'Idioms', 'publication_year': 2001, 'doi': None,
                      'authorships': [{'author': {'display_name': 'A. Kleinman'}}], 'abstract_inverted_index': ABSTRACT}]}


class AutoResearchTest(unittest.TestCase):
    def test_without_ai_uses_real_sentences(self):
        with mock.patch.dict('os.environ', {}, clear=True):
            r = ar.research('anthropology of depression', fetch=lambda *a, **k: WORKS)
        self.assertEqual(r['findings'][0]['quote'], 'Depression is understood through local idioms of distress.')
        self.assertFalse(r['ai'])

    def test_invented_quotes_are_dropped(self):
        def fetch(url, body=None, headers=None, timeout=60):
            if body is None:
                return WORKS
            import json
            return {'choices': [{'message': {'content': json.dumps({'summary': 's', 'themes': ['t'], 'findings': [
                {'source': 1, 'quote': 'understood through local idioms of distress', 'theme': 't', 'why': 'w'},
                {'source': 1, 'quote': 'Depression is a purely biological disease everywhere.', 'theme': 't', 'why': 'w'}]})}}]}
        with mock.patch.dict('os.environ', {'DD_AI_API_KEY': 'x'}, clear=True):
            r = ar.research('anthropology of depression', fetch=fetch)
        self.assertEqual([f['quote'] for f in r['findings']], ['understood through local idioms of distress'])

    def test_rejects_too_short_question(self):
        with self.assertRaises(ValueError):
            ar.research('hi', fetch=lambda *a, **k: WORKS)


if __name__ == '__main__':
    unittest.main()
