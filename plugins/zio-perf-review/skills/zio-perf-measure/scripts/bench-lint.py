#!/usr/bin/env python3
"""Flag common defects in JMH benchmark sources (Scala).

Usage: bench-lint.py [--list] [--strict] <file-or-dir> [...]

Checks, per file that contains @Benchmark:
  FORK1      @Fork(1) or @Fork(0): one JVM cannot show run-to-run variance. Override with -f on the command line.
  NOFORK     no @Fork annotation: JMH default applies (5); informational.
  WARMUP0    @Warmup(iterations = 0): measures cold code.
  UNITRET    (only with --strict) a @Benchmark method declared ': Unit =' with no Blackhole parameter. A method
             that runs an effect through the runtime is fine; one that only computes a pure value is not, because
             the JIT may delete the work. Most hits in zio/zio are the fine kind, so this is off by default.
  NOSTATE    @Benchmark in a class without @State: fields may be constant-folded.
  UNUSEDPARAM  a @Param field whose name appears nowhere else in the file.
  SETUPININV  @Setup(Level.Invocation): setup cost and timer overhead inside every call.

--list prints one line per benchmark class instead: path, forks, threads, mode, methods.

Heuristic text checks: every hit is a reason to read the file, not a verdict.
Exit code: 0 no findings, 1 findings, 2 usage error. Standard library only.
"""
import os
import re
import sys

BENCH = re.compile(r'@Benchmark\b')
METHOD = re.compile(r'@Benchmark\b(?:\s*@\w+(?:\([^)]*\))?)*\s*def\s+(\w+)\s*(\([^)]*\))?\s*(?::\s*([^=\n{]+?))?\s*=')
FORK = re.compile(r'@Fork\(\s*(?:value\s*=\s*)?(\d+)')
THREADS = re.compile(r'@Threads\(\s*(\d+|Threads\.MAX)')
MODE = re.compile(r'Mode\.(\w+)')
WARMUP0 = re.compile(r'@Warmup\([^)]*iterations\s*=\s*0\b')
PARAM = re.compile(r'@Param\([^\n]*\)\s*(?:private(?:\[\w+\])?\s+)?var\s+(\w+)')
SETUP_INV = re.compile(r'@Setup\(\s*Level\.Invocation\s*\)')


def strip_comments(src):
    src = re.sub(r'/\*.*?\*/', lambda m: '\n' * m.group(0).count('\n'), src, flags=re.S)
    return re.sub(r'//[^\n]*', '', src)


def scala_files(paths):
    for p in paths:
        if os.path.isdir(p):
            for root, _, names in os.walk(p):
                for n in sorted(names):
                    if n.endswith('.scala'):
                        yield os.path.join(root, n)
        elif os.path.isfile(p):
            yield p
        else:
            sys.stderr.write('not found: %s\n' % p)
            sys.exit(2)


def line_of(src, pos):
    return src.count('\n', 0, pos) + 1


def lint(path, src):
    out = []
    forks = FORK.findall(src)
    if not forks:
        out.append((1, 'NOFORK', 'no @Fork: JMH default of 5 forks applies'))
    for m in FORK.finditer(src):
        if int(m.group(1)) <= 1:
            out.append((line_of(src, m.start()), 'FORK1', '@Fork(%s): pass -f 3 or more when measuring' % m.group(1)))
    for m in WARMUP0.finditer(src):
        out.append((line_of(src, m.start()), 'WARMUP0', 'zero warm-up iterations'))
    if '@State' not in src:
        out.append((1, 'NOSTATE', '@Benchmark without @State on the class'))
    for m in METHOD.finditer(src):
        name, params, ret = m.group(1), m.group(2) or '', (m.group(3) or '').strip()
        if ret == 'Unit' and 'Blackhole' not in params:
            out.append((line_of(src, m.start()), 'UNITRET',
                        '%s returns Unit and takes no Blackhole: check the result is consumed' % name))
    for m in PARAM.finditer(src):
        name = m.group(1)
        if len(re.findall(r'\b%s\b' % re.escape(name), src)) <= 1:
            out.append((line_of(src, m.start()), 'UNUSEDPARAM', '@Param %s is never read' % name))
    for m in SETUP_INV.finditer(src):
        out.append((line_of(src, m.start()), 'SETUPININV', '@Setup(Level.Invocation) runs inside every call'))
    return sorted(out)


def main(argv):
    args = [a for a in argv if a not in ('--list', '--strict')]
    listing = '--list' in argv
    strict = '--strict' in argv
    if not args or args[0] in ('-h', '--help'):
        sys.stdout.write(__doc__)
        return 2
    found = 0
    checked = 0
    for path in scala_files(args):
        with open(path, encoding='utf-8', errors='replace') as f:
            src = strip_comments(f.read())
        if not BENCH.search(src):
            continue
        checked += 1
        if listing:
            forks = ','.join(sorted(set(FORK.findall(src)))) or 'default'
            threads = ','.join(sorted(set(THREADS.findall(src)))) or 'default'
            modes = ','.join(sorted(set(MODE.findall(src)))) or 'default'
            methods = [m.group(1) for m in METHOD.finditer(src)]
            print('%s\tforks=%s\tthreads=%s\tmode=%s\t%d: %s' % (path, forks, threads, modes, len(methods), ' '.join(methods)))
            continue
        for line, code, msg in lint(path, src):
            if code == 'NOFORK' or (code == 'UNITRET' and not strict):
                continue
            found += 1
            print('%s:%d: %s: %s' % (path, line, code, msg))
    if not listing and not found:
        # stderr, so that stdout stays empty for scripts that test it
        sys.stderr.write('bench-lint: %d benchmark file(s) checked, no hits\n' % checked)
    return 1 if found else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
