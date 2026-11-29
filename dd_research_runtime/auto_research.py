"""Research-first: search publications for a question, then pull exact quotes from their abstracts.

With DD_AI_API_KEY set, an OpenAI-compatible model picks and groups quotes. Without it, the
first sentences of each abstract are used. Either way every quote is checked word for word
against its abstract, so nothing invented reaches the user.
"""
import json
import os
import re
import urllib.parse
import urllib.request

OPENALEX = 'https://api.openalex.org/works'


def _get_json(url, body=None, headers=None, timeout=60):
    data = json.dumps(body).encode('utf-8') if body is not None else None
    request = urllib.request.Request(url, data=data, headers={'User-Agent': 'double-diamond', **(headers or {})})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read())


def abstract_text(inverted):
    if not inverted:
        return ''
    words = {}
    for word, positions in inverted.items():
        for p in positions:
            words[p] = word
    return ' '.join(words[i] for i in sorted(words))


def _norm(value):
    return re.sub(r'\s+', ' ', value).strip().lower()


def is_verbatim(quote, text):
    return len(quote.strip()) >= 20 and _norm(quote) in _norm(text)


def search_sources(question, fetch=_get_json, limit=12):
    query = urllib.parse.urlencode({'search': question, 'per_page': limit, 'filter': 'has_abstract:true',
                                    'select': 'id,title,publication_year,doi,authorships,abstract_inverted_index'})
    sources = []
    for work in fetch(OPENALEX + '?' + query).get('results', []):
        text = abstract_text(work.get('abstract_inverted_index'))[:2500]
        if not text:
            continue
        authors = ', '.join(a['author']['display_name'] for a in work.get('authorships', [])[:3]) or 'Unknown author'
        sources.append(dict(label=f"{authors} — {work.get('title') or 'Untitled'} ({work.get('publication_year') or 'n.d.'})",
                            url=work.get('doi') or work.get('id'), text=text))
    return sources


def _ask_model(question, sources, fetch):
    base = os.environ.get('DD_AI_BASE_URL', 'https://api.openai.com/v1').rstrip('/')
    model = os.environ.get('DD_AI_MODEL', 'gpt-4.1-mini')
    prompt = ('Using ONLY the numbered abstracts, answer the question. Return JSON with keys summary (3-4 plain sentences), '
              'themes (3-5 short labels) and findings (6-10 items with source number, quote copied word for word '
              'from that abstract, theme, and why: one plain sentence on what it suggests and its limit). Skip off-topic sources.\n\n'
              f'Question: {question}\n\n' + '\n\n'.join(f'[{i+1}] {s["label"]}\n{s["text"]}' for i, s in enumerate(sources)))
    reply = fetch(base + '/chat/completions', {'model': model, 'response_format': {'type': 'json_object'},
                                               'messages': [{'role': 'user', 'content': prompt}]},
                  {'Authorization': 'Bearer ' + os.environ['DD_AI_API_KEY'], 'Content-Type': 'application/json'}, 120)
    return json.loads(reply['choices'][0]['message']['content'])


def _first_sentences(sources):
    findings = []
    for i, s in enumerate(sources[:8]):
        sentence = re.split(r'(?<=[.!?])\s+', s['text'])[0]
        findings.append(dict(source=i + 1, quote=sentence, theme='Unsorted', why='Opening sentence of the abstract.'))
    return dict(summary='', themes=[], findings=findings)


def research(question, fetch=_get_json):
    question = (question or '').strip()
    if not 5 <= len(question) <= 400:
        raise ValueError('Write a question between 5 and 400 characters.')
    try:
        sources = search_sources(question, fetch)
    except OSError:
        raise RuntimeError('The publication search is not responding. Check your internet connection and try again.') from None
    if not sources:
        return dict(summary='', themes=[], findings=[], ai=False, note='No publications matched. Try wording the question differently.')
    ai = bool(os.environ.get('DD_AI_API_KEY'))
    note = None
    if ai:
        try:
            draft = _ask_model(question, sources, fetch)
        except (OSError, KeyError, ValueError):
            draft, ai, note = _first_sentences(sources), False, 'The AI service did not answer, so these are the opening sentences of each abstract.'
    else:
        draft = _first_sentences(sources)
        note = 'No AI service is set up, so these are the opening sentences of each abstract. Set DD_AI_API_KEY for summaries and themes.'
    findings = []
    for f in draft.get('findings', []):
        n = f.get('source')
        if not isinstance(n, int) or not 1 <= n <= len(sources):
            continue
        s = sources[n - 1]
        if not is_verbatim(str(f.get('quote', '')), s['text']):
            continue  # never show a quote that is not really in the source
        findings.append(dict(id=f'{len(findings)+1:02d}', quote=f['quote'].strip(), source=s['label'], url=s['url'],
                             theme=str(f.get('theme', '')), why=str(f.get('why', ''))))
    return dict(summary=str(draft.get('summary', '')), themes=[str(t) for t in draft.get('themes', [])][:5],
                findings=findings, ai=ai, note=note)
