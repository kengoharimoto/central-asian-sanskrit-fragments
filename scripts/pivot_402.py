#!/usr/bin/env python3
"""Chinese and Tibetan pivot search for the leaf Or.15009/402 + 161 (sentences restored across the two pieces).

Each sentence (restored where the catalogue restores it) is translated with the local Ollama model
mitra-chat-qwen into classical Chinese and into Tibetan, and each translation is searched in its own language
on the local Dharmamitra stack (semantic, do_ranking false, max_depth 30), with the functions of
research/turfan-sht/scripts/pivot_search.py (same cache). Output: results/pivot_or15009_402.tsv and a summary
of works by number of sentences that reach them.

Usage: python3 -I scripts/pivot_402.py
"""
import re
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, 'scripts_private')      # where pivot_search.py is (not distributed)
import pivot_search as ps      # noqa: E402

S = {
    'Or.15009/402+161': [
        ('A1-2', 'nava prakārā navabhir ānantaryamārgair navabhiś ca vimuktimārgaiḥ prahīyante vijñānānantyāyatane nava prakārāḥ'),
        ('A3', 'parisamāptam ārūpyavairāgyam ayaṃ tatra viśeṣo naivasaṃjñānāsaṃjñāyatane'),
        ('A4-5', 'vajropamasamādhau traidhātukānāṃ darśanaprahātavyānām anuśayānāṃ bhāvanāprahātavyānām aṣṭānāṃ prahāṇaṃ saṃkalayati ekāṃ visaṃyogaprāptiṃ sākṣātkaroti'),
        ('A6', 'navame vimuktimārge anāsravā bhūmayas traidhātukāni ca kuśalamūlāni bhāvanāṃ gacchanti'),
        ('A7-B1', 'tatrāryapudgalaḥ saṃvṛtijñānena vairāgyaṃ gacchati yāvad ākiṃcanyāyatanāt saptabhyo jñānebhyo \'nyatarānyatareṇa vairāgyaṃ gacchati naivasaṃjñānāsaṃjñāyatanād vairāgyaṃ caturbhyo \'nvayajñānebhyaḥ'),
        ('B2-3', 'ṣaṭprakāropalikhitaḥ saha satyābhisamayāt sakṛdāgāmiphalaṃ prāpnoti aṣṭaprakāropalikhitaḥ saha satyābhisamayād anāgāmiphalaṃ prāpnoti'),
        ('B3-5', 'prāpte \'nāgāmiphale pratisīmam avatarati krameṇa yad aprahīṇaṃ tat prajahāti yāvad arhattvaṃ prāpnoti prathamadvitīyatṛtīyacaturthadhyānavītarāgāś ca'),
        ('B6', 'ākiṃcanyāyatanavītarāgaḥ catustriṃśatime kṣaṇe anuttarāṃ samyaksaṃbodhim avāpnuvanti'),
        ('B6-7', 'amitabalaparākramaś ca buddhaḥ dharmaṃ tathāmṛtarasāyanaprāptam saṃghaṃ ca'),
    ],
}
MODEL = 'mitra-chat-qwen:latest'


def work(seg):
    return seg.split(':')[0]


def main():
    ps.CACHE.mkdir(parents=True, exist_ok=True)
    rows = []
    for fid, sents in S.items():
        for lab, skt in sents:
            for lang, target in (('zh', ps.ZH_TARGET), ('bo', 'Tibetan')):
                t = ps.tr(skt, target, MODEL)
                if not t:
                    continue
                body = {'search_input': t[:500], 'search_type': 'semantic', 'filter_source_language': lang,
                        'max_depth': 30, 'do_ranking': False}
                if lang == 'bo':
                    body['input_encoding'] = 'tibetan'
                for rank, h in enumerate(ps.primary(body)[:10]):
                    rows.append([fid, lab, lang, rank, h['seg'], h['title'][:60], re.sub(r'\s+', ' ', h['text'])[:160], t[:120]])
            print(f'  {fid} {lab} done', file=sys.stderr)
    out = HERE / 'results' / 'pivot_or15009_402.tsv'
    with open(out, 'w', encoding='utf-8') as fh:
        fh.write('frag\tline\tlang\trank\tsegment\twork\ttext\ttranslation\n')
        for r in rows:
            fh.write('\t'.join(str(x).replace('\t', ' ') for x in r) + '\n')
    for fid in S:
        print('==', fid)
        for lang in ('zh', 'bo'):
            cnt = defaultdict(set)
            for r in rows:
                if r[0] == fid and r[2] == lang:
                    cnt[(work(r[4]), r[5])].add(r[1])
            top = sorted(cnt.items(), key=lambda kv: -len(kv[1]))[:12]
            for (w, title), labs in top:
                print(f'  {lang}\t{len(labs)}\t{w}\t{title}\t{",".join(sorted(labs))}')


if __name__ == '__main__':
    main()
