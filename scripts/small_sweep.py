#!/usr/bin/env python3
"""Small-fragment sweep: SHT / BLSF fragments against the Abhidharmadīpa and its Vṛtti.

The Turfan matcher (research/turfan-sht/scripts/shingle_match.py) needs 10-letter shingles and so cannot see a
scrap whose longest run has 11 letters. Here the target is one work, so short matches can count:

  * fold loosely (as the Turfan matcher, and all nasals -> m, since anusvāra and class nasal alternate);
  * for every run of a fragment find the maximal matches of >= MINLEN folded letters in the target;
  * drop a match whose string is common in the background (target + decoys: Kośabhāṣya, Yaśomitra);
  * slide a window of WIN folded letters over the target; a window scores, per run, its longest surviving
    match (letters), summed over runs; the number of runs and their order (longest increasing run sequence)
    are reported;
  * the same score is computed on each decoy; a fragment is of interest when the Dīpa score is clearly above
    the decoy score.

Usage: python3 -I small_sweep.py [--only "SHT 3424"] [--out results/small_sweep.tsv]
"""
import argparse
import json
import re
import sys
import unicodedata
from bisect import bisect_right
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
TURFAN = Path('data/fragments')      # the parsed catalogue entries (not distributed)
LIB = Path('data/etexts')             # the Sanskrit e-texts (not distributed)
TARGETS = {
    'dipa': LIB / 'various/vimalamitra_abhidharmadipavibhasaprabhavrtti.txt',
    'akbh': LIB / 'abhidharmakosa/vasubandhu_abhidharmakosabhasya.txt',
    'vyakhya': LIB / 'abhidharmakosa/yasomitra_abhidharmakosavyakhya.txt',
}
MINLEN, SEED, WIN, MAXBG, MAXSEED = 6, 5, 6000, 6, 400


def fold(s):
    s = unicodedata.normalize('NFD', s.lower())
    s = ''.join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r'[^a-z]', '', s)
    s = s.replace('b', 'v').replace('n', 'm')
    s = re.sub(r'([kgcjtdpvmyl])\1', r'\1', s)
    return s


def fold_with_map(text):
    out, lines = [], []
    for ln, line in enumerate(text.split('\n'), 1):
        f = fold(line)
        out.append(f)
        lines.extend([ln] * len(f))
    s = ''.join(out)
    # folding joins lines, so a geminate can arise across a line break; harmless
    return s, lines


def cut_runs(lines):
    runs = []
    for line in lines:
        line = re.sub(r'\^\d+', ' ', line)
        line = re.sub(r'^\s*[\w]{1,2}\s+', '', line, count=1)
        for part in re.split(r'///|\+|\.\.|(?<=\s)\.(?=\s)|○|\|', line):
            part = re.sub(r'[\[\]()<>{}=*\\]', '', part)
            if len(fold(part)) >= MINLEN:
                runs.append(part.strip())
    return runs


def load_fragments():
    frs, seen = [], set()
    for name in ['fragments', 'generic', 'controls', 'cas_fragments']:
        for l in open(TURFAN / f'{name}.jsonl', encoding='utf-8'):
            d = json.loads(l)
            if d['id'] in seen:
                continue
            seen.add(d['id'])
            frs.append({'id': d['id'], 'set': name, 'title': d.get('idp_title', ''), 'runs': d['runs']})
    for l in open(TURFAN / 'cas_entries.jsonl', encoding='utf-8'):
        d = json.loads(l)
        if d['id'] in seen or not d.get('lines'):
            continue
        seen.add(d['id'])
        frs.append({'id': d['id'], 'set': 'cas_identified', 'title': d.get('title', '') or d.get('header', ''),
                    'runs': cut_runs(d['lines'])})
    return frs


G = {}


def init():
    G['t'] = {}
    for name, path in TARGETS.items():
        s, lines = fold_with_map(path.read_text(encoding='utf-8', errors='replace'))
        idx = defaultdict(list)
        for i in range(len(s) - SEED + 1):
            idx[s[i:i + SEED]].append(i)
        G['t'][name] = (s, lines, idx)
    G['bg'] = '\x00'.join(v[0] for v in G['t'].values())
    G['bgc'] = {}


def bgcount(sub):
    c = G['bgc'].get(sub)
    if c is None:
        c = G['bg'].count(sub)
        G['bgc'][sub] = c
    return c


def matches(run, name):
    """Maximal matches (pos in target, offset in run, length) of >= MINLEN letters."""
    s, _, idx = G['t'][name]
    out, done = [], set()
    for i in range(len(run) - SEED + 1):
        ps = idx.get(run[i:i + SEED])
        if not ps or len(ps) > MAXSEED:
            continue
        for p in ps:
            if (p - i) in done:
                # this diagonal was extended already from an earlier seed covering i
                if any(a <= i < a + n for a, n, d in out_diag.get(p - i, ())):
                    continue
            a, q = i, p
            while a > 0 and q > 0 and run[a - 1] == s[q - 1]:
                a -= 1
                q -= 1
            n = 0
            while a + n < len(run) and q + n < len(s) and run[a + n] == s[q + n]:
                n += 1
            done.add(p - i)
            out_diag.setdefault(p - i, []).append((a, n, q))
            if n >= MINLEN:
                out.append((q, a, n))
    return out


out_diag = {}


def lis(seq):
    tails = []
    for x in seq:
        k = bisect_right(tails, x)
        if k == len(tails):
            tails.append(x)
        else:
            tails[k] = x
    return len(tails)


def score(fr, name):
    s, lines, _ = G['t'][name]
    hits = []                                 # (pos, run idx, len, string)
    for ri, run in enumerate(fr['fruns']):
        out_diag.clear()
        for q, a, n in set(matches(run, name)):
            sub = run[a:a + n]
            if bgcount(sub) > MAXBG:
                continue
            hits.append((q, ri, n, sub))
    hits.sort()
    best, j = None, 0
    for i in range(len(hits)):
        while hits[i][0] - hits[j][0] > WIN:
            j += 1
        per = {}
        for h in hits[j:i + 1]:
            if h[1] not in per or h[2] > per[h[1]][2]:
                per[h[1]] = h
        sc = sum(h[2] for h in per.values())
        if best is None or (sc, len(per)) > (best[0], best[1]):
            best = (sc, len(per), per)
    if best is None:
        return 0, 0, 0, '', ''
    sc, nr, per = best
    hs = sorted(per.values())
    order = [h[1] for h in hs]
    o = max(lis(order), lis([-x for x in order]))
    # recto and verso may be listed in either order: allow one swap of two ascending blocks
    for cut in range(1, len(order)):
        o = max(o, lis(order[cut:] + order[:cut]))
    loc = f'{lines[hs[0][0]]}-{lines[hs[-1][0]]}'
    return sc, nr, o, loc, ' | '.join(f'{h[1]}:{h[3]}' for h in hs)


def work(fr):
    fr['fruns'] = []
    for r in fr['runs']:
        f = fold(r)
        if len(f) >= MINLEN and f not in fr['fruns']:
            fr['fruns'].append(f)
    legible = sum(len(f) for f in fr['fruns'])
    if not fr['fruns'] or legible > 6000:      # the large manuscripts are not the question
        return None
    res = {n: score(fr, n) for n in TARGETS}
    d = res['dipa']
    decoy = max(res['akbh'][0], res['vyakhya'][0])
    return (fr['id'], fr['set'], fr['title'][:80].replace('\t', ' '), len(fr['fruns']), legible,
            d[0], d[1], d[2], res['akbh'][0], res['vyakhya'][0], d[0] - decoy, d[3], d[4])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', nargs='*')
    ap.add_argument('--out', default=str(HERE / 'results' / 'small_sweep.tsv'))
    ap.add_argument('--workers', type=int, default=48)
    a = ap.parse_args()
    frs = load_fragments()
    if a.only:
        frs = [f for f in frs if f['id'] in a.only]
    print(f'{len(frs)} fragments', file=sys.stderr)
    rows = []
    with Pool(a.workers, initializer=init) as pool:
        for n, r in enumerate(pool.imap_unordered(work, frs, chunksize=4), 1):
            if r:
                rows.append(r)
            if n % 500 == 0:
                print(f'  {n}/{len(frs)}', file=sys.stderr)
    rows.sort(key=lambda r: (-r[10], -r[5]))
    with open(a.out, 'w', encoding='utf-8') as fh:
        fh.write('frag\tset\ttitle\truns\tlegible\tdipa\tdipa_runs\tdipa_order\takbh\tvyakhya\tmargin\t'
                 'vrtti_lines\tmatched\n')
        for r in rows:
            fh.write('\t'.join(map(str, r)) + '\n')
    print(f'{len(rows)} rows -> {a.out}', file=sys.stderr)


if __name__ == '__main__':
    main()
