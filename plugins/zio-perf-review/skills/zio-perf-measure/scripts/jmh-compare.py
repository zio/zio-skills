#!/usr/bin/env python3
"""Compare JMH JSON results of a base build and a head build.

Usage: jmh-compare.py [--noise PCT] [--metric NAME] [--md] <label>=<file.json>[,<file.json>...] <label>=<...> [...]

The first label is the baseline. Several files per label are pooled (alternating rounds).
For each benchmark (and parameter set) and each metric, prints mean, 99.9% error and the number of
fork results per label, then the change against the baseline and a verdict:

  better / worse   the score ranges (mean +- error) do not overlap and the change is above --noise
  inconclusive     the ranges overlap, or the change is below --noise (default 3 percent)
  too few forks    fewer than 3 fork results on a side: no verdict is given (the range from 2 forks is
                   too wide to mean anything); the means are still printed
  unstable         the error on one side is more than half its mean: rerun with more forks

"better" follows the direction of the metric: higher for thrpt, lower for avgt/sample/ss and for
gc.alloc.rate.norm (bytes per operation).

Metrics: the primary metric, plus gc.alloc.rate.norm when the run used -prof gc. --metric limits the
output to metrics whose name contains NAME. --md prints a Markdown table.

The range is recomputed from the per-fork means when rounds are pooled: mean +- t * sd / sqrt(n),
with the two-sided 99.9% Student t value. This treats each fork as one sample, which is stricter than the
error JMH prints (JMH pools every iteration of every fork). Exit code 0; 2 on usage or read errors.
Standard library only.
"""
import json
import math
import sys

# two-sided 99.9% Student t, by degrees of freedom
T999 = {1: 636.62, 2: 31.599, 3: 12.924, 4: 8.610, 5: 6.869, 6: 5.959, 7: 5.408, 8: 5.041, 9: 4.781,
        10: 4.587, 11: 4.437, 12: 4.318, 13: 4.221, 14: 4.140, 15: 4.073, 16: 4.015, 17: 3.965,
        18: 3.922, 19: 3.883, 20: 3.850, 25: 3.725, 30: 3.646, 40: 3.551, 60: 3.460, 120: 3.373}


def t999(df):
    if df in T999:
        return T999[df]
    keys = sorted(T999)
    for k in keys:
        if k >= df:
            return T999[k]
    return 3.291


def stats(values):
    n = len(values)
    mean = sum(values) / n
    if n < 2:
        return mean, float('nan'), n
    var = sum((v - mean) ** 2 for v in values) / (n - 1)
    return mean, t999(n - 1) * math.sqrt(var / n), n


def fork_means(raw):
    return [sum(fork) / len(fork) for fork in raw if fork]


def load(files):
    """-> {(benchmark, params, metric): {'forks': [...], 'unit': str, 'mode': str}}"""
    out = {}
    for path in files:
        try:
            with open(path) as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            sys.stderr.write('cannot read %s: %s\n' % (path, e))
            sys.exit(2)
        for r in data:
            params = ','.join('%s=%s' % kv for kv in sorted((r.get('params') or {}).items()))
            name = r['benchmark']
            metrics = [('primary', r['primaryMetric'])]
            sec = r.get('secondaryMetrics') or {}
            for k in sorted(sec):
                if k.endswith('gc.alloc.rate.norm'):
                    metrics.append(('gc.alloc.rate.norm', sec[k]))
            for mname, m in metrics:
                key = (name, params, mname)
                slot = out.setdefault(key, {'forks': [], 'unit': m.get('scoreUnit', ''), 'mode': r.get('mode', '')})
                raw = m.get('rawData')
                slot['forks'].extend(fork_means(raw) if raw else [m['score']])
    return out


def lower_is_better(mode, metric):
    return metric != 'primary' or mode != 'thrpt'


def fmt(x):
    if x != x:
        return 'n/a'
    ax = abs(x)
    if 0 < ax < 0.001:
        return '%.1e' % x
    if ax >= 1000:
        return '%.0f' % x
    if ax >= 10:
        return '%.1f' % x
    return '%.3f' % x


def main(argv):
    noise, metric_filter, md, specs = 3.0, None, False, []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == '--noise':
            noise = float(argv[i + 1]); i += 2; continue
        if a == '--metric':
            metric_filter = argv[i + 1]; i += 2; continue
        if a == '--md':
            md = True; i += 1; continue
        if a in ('-h', '--help'):
            sys.stdout.write(__doc__); return 2
        specs.append(a); i += 1
    if len(specs) < 2 or any('=' not in s for s in specs):
        sys.stdout.write(__doc__)
        return 2
    labels, data = [], {}
    for s in specs:
        label, files = s.split('=', 1)
        labels.append(label)
        data[label] = load(files.split(','))
    base = labels[0]
    keys = sorted(set().union(*[set(d) for d in data.values()]))
    rows = []
    for key in keys:
        name, params, metric = key
        if metric_filter and metric_filter not in (metric if metric != 'primary' else 'primary'):
            continue
        if key not in data[base]:
            continue
        b = data[base][key]
        bm, be, bn = stats(b['forks'])
        short = name.split('.')[-2] + '.' + name.split('.')[-1] if '.' in name else name
        label_name = short + (' [' + params + ']' if params else '')
        unit = b['unit'] if metric == 'primary' else 'B/op'
        for label in labels[1:]:
            if key not in data[label]:
                continue
            h = data[label][key]
            hm, he, hn = stats(h['forks'])
            change = (hm - bm) / bm * 100 if bm else float('nan')
            if metric == 'gc.alloc.rate.norm' and max(abs(bm), abs(hm)) < 1.0:
                # under one byte per operation on both sides: nothing is allocated, the ratio is meaningless
                rows.append((label_name, metric, unit, '%s (n=%d)' % (fmt(bm), bn), label,
                             '%s (n=%d)' % (fmt(hm), hn), 'n/a', 'no allocation on either side'))
                continue
            if bn < 3 or hn < 3:
                verdict = 'too few forks'
            elif (bm and be > abs(bm) / 2) or (hm and he > abs(hm) / 2):
                verdict = 'unstable'
            else:
                overlap = not (bm + be < hm - he or hm + he < bm - be)
                if overlap or abs(change) < noise:
                    verdict = 'inconclusive'
                else:
                    improved = (hm < bm) if lower_is_better(b['mode'], metric) else (hm > bm)
                    verdict = 'better' if improved else 'worse'
            rows.append((label_name, metric if metric != 'primary' else b['mode'], unit,
                         '%s ± %s (n=%d)' % (fmt(bm), fmt(be), bn), label,
                         '%s ± %s (n=%d)' % (fmt(hm), fmt(he), hn), '%+.1f%%' % change, verdict))
    head = ('benchmark', 'metric', 'unit', base, 'vs', 'score', 'change', 'verdict')
    if md:
        print('| ' + ' | '.join(head) + ' |')
        print('|' + '---|' * len(head))
        for r in rows:
            print('| ' + ' | '.join(r) + ' |')
    else:
        widths = [max(len(str(x[i])) for x in rows + [head]) for i in range(len(head))]
        for r in [head] + rows:
            print('  '.join(str(c).ljust(w) for c, w in zip(r, widths)).rstrip())
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
