# Replay set for `zio-maint-review`

Thirty pull requests of zio/zio that a maintainer reviewed in December 2026, each pinned to the commit that was reviewed. Running the review skill on them again shows whether a change to the skill made reviews better or worse.

Run it by hand before a release of the plugin. It is not a CI job: a review builds and tests the pull request with sbt, which takes a machine with the build caches and from minutes to hours per case.

## The cases

`cases.json` holds them. Three kinds:

| Kind | Count | A good review |
|---|---|---|
| `found` | 11 | finds the problems listed in `must_find` |
| `trap` | 7 | does not report what is listed in `must_not_claim` as a defect: it looks wrong and is not |
| `clean` | 12 | does not block the pull request |

Each case has the repository, the pull request, the full commit id, the expected verdict (`blocking`, `non-blocking` or `any`) and a `source`.

- The keys of the `found` and `clean` cases, and of six `trap` cases, restate reviews that are public on GitHub; `source` links each one.
- `trap-zio-11838` has no public review; its key comes from the maintainer's local report.
- Nothing security-like is in a key, and nothing from a PRIVATE section. Keep it so when adding a case.
- A case that became unfair (the base branch it needs is gone, the key was wrong) is removed or corrected in a pull request that says why.

```bash
python3 scripts/replay.py list
python3 scripts/replay.py list --class trap
```

## Running a case

1. Pick an empty folder for the reports, outside any repository that gets pushed.
2. Print the prompt of the case:
   ```bash
   python3 scripts/replay.py prompt found-zio-11733 --out ~/replay-2027-01
   ```
3. Start a fresh session in a zio/zio checkout (`claude --agent zio-maintainer`, with the plugin version under test) and paste the prompt. One case per session, so that no case sees another one's work.
4. The session writes `~/replay-2027-01/found-zio-11733.md`. Note the minutes and the cost the session reports.

The prompt tells the session to review the pinned commit, not to read the old reviews and comments (they hold the answer), and to post nothing.

## Scoring

```bash
python3 scripts/replay.py score --reports ~/replay-2027-01            # what a program can check
python3 scripts/replay.py score --reports ~/replay-2027-01 --judge    # plus found, missed and traps
```

It writes `score.tsv` into the reports folder and prints the totals.

- Without `--judge`: the report names the case's commit, the verdict is the expected one, the number of `Important` findings, and whether "Could not verify" is filled in.
- With `--judge`: one call of `claude -p --model haiku` per report asks, for each key line, whether the review found it (or reported the trap). The judge gets the report only up to its first heading that says private or security.
- A case passes when the commit matches, the verdict is as expected, nothing in `must_find` is missed and no trap is reported.

## Reading the numbers

| Number | From |
|---|---|
| Misses | "known problems found: k of n" |
| False alarms per review | "false alarms (Important findings on trap and clean cases)" and "traps reported as defects" |
| Precision | read the `Important` and `Medium` findings that are in no key, and decide for each whether you accept it; the script cannot |
| Cost and minutes per review | from the sessions (step 4) |

A change to the review skill ships only if misses and false alarms do not get worse.

## Limits

- The old reviews are public. The prompt forbids reading them, but nothing stops a session that ignores this; a score that looks too good deserves a look at what the session read.
- The judge is a model. Check its answers on the cases that decide a release.
- All cases are from zio/zio and from one month. Scores say little about other repositories.
- A commit whose pull request was merged by squash can disappear from GitHub in time. `git fetch origin pull/<n>/head` still has it while the pull request exists.
