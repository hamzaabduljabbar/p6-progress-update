# p6-progress-update

A Claude skill that updates a Primavera P6 schedule from site progress reports. It matches each report line to an activity, writes one
file to import back into P6, and asks the planner about anything unclear instead of guessing.

## Install

1. `git clone https://github.com/hamzaabduljabbar/p6-progress-update` into `~/.claude/skills/` (Windows: `C:\Users\<you>\.claude\skills\`), or
   download the ZIP and put the folder there as `p6-progress-update`.
2. `py -m pip install -r requirements.txt` (tested on Python 3.12 and 3.14; scanned reports also need Tesseract).
3. Check it: `py tests/example.py` ends in PASS.
4. In Claude Code: "update my P6 schedule from this site report" and give it the report, last month's XER and the new data date.

[SKILL.md](SKILL.md) has the full workflow. `example/` is a small made-up job to try it on.

## How it works

```
last update (XER) + progress reports (Excel, CSV, PDF tables, written reports)
   -> every report line matched to an activity (with a confidence level)
   -> checks: future actuals, finish before start, changed actuals, 100% with no finish,
              sources that disagree, out-of-sequence starts, missing remaining durations, no report
   -> import-into-p6.xer: one file to import back into P6
   -> progress-update.xlsx: Questions (ranked, with answer cells), Exceptions, Matches, Change log
```

It does not calculate forecast dates. You import the file into P6 and run Tools > Schedule, so P6's own
scheduling options (Retained Logic etc.) decide the dates. See [LEARN.md](LEARN.md) for why.

## Dashboard

Every run also writes `dashboard.html`, one offline page: what matched, what changes in P6, what was held back, hours, and progress by area.
The planner answers the questions on the page (it checks dates and figures as they type), saves `answers.json`, and re-runs with
`--answers answers.json`. Same answers as the workbook = the same P6 file, byte for byte (`tests/dashboard_check.py`). An answers file for another
project or data date is refused. Unsaved answers stay in that browser only.

## Run

```
py -I scripts/update.py --xer last-update.xer --data-date 2013-07-12 --reports sub.xlsx site-meeting.csv --out out/job
```

Report columns are found by their headers ("Activity ID", "Description", "% Complete", "Actual Start", "Days Left", ...).
Dates like 04/05/2013 are read day-first unless the file proves otherwise, or you pass `--monthfirst`.

## Rules
- Activity ID match = HIGH. A unique name (+ area) match = MEDIUM. Anything weaker is a question and is never imported.
- A line with an ERROR is never imported. It goes to Exceptions and Questions.
- No remaining duration in the report -> two suggestions are shown (planned rate, rate so far) but nothing is applied.
  60% done does not mean 40% of the time is left.

## Test
`tests/example.py` and `tests/claims_check.py` run out of the box. The others need real project files that aren't included.

`tests/corpus.py` takes every pair of consecutive real updates in the DSLIB project library (Ghent University,
real tracked progress), writes messy reports from the later update with known planted errors, runs the tool on the
earlier update and scores it against the real later update.

## Back into P6: one file
The tool writes `import-into-p6.xer`: your own export with this period's status and the new data date written in, everything else
byte for byte as it was. Import it with "Update Existing Project", then Schedule. On two projects its values match what P6 itself
saved for the same update (`tests/xer_check.py`). Confirmed in P6 Professional 25 with "Update Existing Project" (C2016-07, Nov -> Dec 2014): all 111 activities match the real December status, links and data date intact.

It falls back to Excel files (three imports) when the XER holds more than one project or lacks a column it needs.

## PDF tables
Give a P6 printout or a tabular PDF straight to `--reports`. Cells are read from the word positions and the drawn grid. A date cut off by a
narrow column ("21-Aug-2") is never completed by guessing: it's accepted only as a repeat of a date P6 already holds, otherwise it's a question.

## Written reports
```
py scripts/read_text.py report.pdf --out job          -> job/report.txt, numbered lines
(Claude reads it and writes job/report-claims.csv, one row per statement with its exact quote)
py scripts/claims.py job/report.txt job/report-claims.csv   -> job/report-checked.csv, goes to --reports
```
The checker refuses a claim whose quote isn't in the report word for word, whose number, date or ID isn't in the quote, or whose quote doesn't
mention the work. "Essentially complete", "started in July" and "continuing" become questions. It also lists progress sentences with no claim.

## Tested on real reports
- Oregon DOT OR58 bridges, contractor's P6 printouts, 31 Oct 2024 -> 16 Jan 2025 (`tests/oregon.py`): 505 activities read, remaining duration and
  actual dates identical to a second PDF engine on all 505; 0 wrong values applied. It held two entries that are odd in the contractor's own
  file: an actual start after the data date, and a finish date changed after the fact.
- Bridgeport Harbor 5 monthly narrative reports, June and July 2017 (`tests/connecticut.py`; the schedule is handmade, theirs isn't public):
  caught the warning fabric going from 90% to 85%.

- St Mary's College roof replacement, contractor's report, October 2023 (`tests/stmarys.py`, handmade schedule): 10 finished items matched to the
  right roof; none imported without asking, because the report gives no finish dates. Its "next period" page describes planned work in finished
  words; claiming it as done is refused (`tests/claims_check.py`).

## Questions and answers
The Questions sheet is ranked by how many working days the project finish could slip if a question is left unanswered: the
activity's slip to the new data date, less its total float from the last update. It's an estimate for ordering (on Jungle it said
17 for the top question; P6 showed 21). P6 still calculates the dates.

Fill in the yellow ANSWER cells, save a copy, and re-run with `--answers <copy>.xlsx`. Answers go through the same checks as reports, so an
actual date after the data date is still refused. On Jungle, one round of answers took the import from 52 to 77 of 80 updated
activities, 0 wrong; the last 3 are errors in the contractor's own file. `tests/answer.py` replays this.

## Limits
- Scanned pages go through OCR (Tesseract), and everything read that way is asked about, never imported straight.
- Reading a P6 printout with a Gantt chart takes about 40 seconds for 8 pages.
- Name matching can't separate activities with identical names in the same area. These become questions.
- No Store Period Performance, no expenses.

## Tested in real P6 (Professional 25, 2026-12-22)

One real project (DSLIB C2016-07, 111 activities, Oct -> Nov 2014), exported from P6 after scheduling and compared with the real November update:
25 of 25 imported activities match exactly (status, actual dates, %, remaining duration), the other 86 were left alone, and the only
5 that differ from November are the 5 lines with planted errors, which the tool held back.

- Excel route only: import `import-pass1.xlsx` twice. P6 rejects the actual start of an activity that goes from not started to finished in one update (17 of 25 here); the second import takes it.
- Open only the project being updated. Scheduling runs on every open project.
- Second project: Jungle, a native contractor export (923 activities, Jun -> Jul 2010). 68 of 68 imported activities stored exactly, including 5 in progress with days left; 0 of the other 855 touched. The first try stored remaining durations x8 because P6 read hours as days; they are now written in days (`--p6-units hour` if your P6 shows hours).
- P6 warns "User Preferences used to create this Excel file are not the same" because our USERDATA sheet holds typical settings, not the user's. Open item: copy them from the user's own export.
- Held lines matter: on Jungle one unanswered line ("start villa construction") moved P6's project finish 25 days. Answer the questions before trusting the finish date.
- After every import, export the XER and run `scripts/verify.py`. P6's preferences message doesn't say which setting differs; verify does.
- On Duration % activities P6 drops an imported physical % and works % out from remaining duration, so a report with % but no days left has no effect on the forecast until the planner answers the question.
- An XER that isn't a P6 export may lack tables P6 needs; `scripts/p6_layout.py` rebuilds it.

## Labour, equipment and material units

If the schedule has resources, their actual units, remaining units and costs go into the same single XER. The rules are P6's own:

- **Finished:** actual = planned, remaining = 0.
- **In progress:** actual = planned x duration %.
- **Units % activities:** actual = reported % of the total.

The first two apply only when the project setting "Recalculate Actual Units and Cost when duration % complete changes" is on. These figures are
estimates, not timesheet hours, and the Hours sheet says so on every row.

The tool does not guess when the setting is off, when units were typed in by hand, or when there is a resource curve. It keeps last month's actual
units, marks the row HOURS NEEDED, and waits for the planner's figure in the yellow ANSWER cell (total to date). Read them back with `--answers`.
Expenses are not touched; the Read me sheet lists finished activities that still have expense money remaining.

Checks: `tests/hours_check.py` (rules against units P6 stored), `tests/hours_xer.py` (every field against P6's record), `tests/hours_run.py` (whole tool).

Confirmed in P6 Professional 25 (23 Dec 2026, "Update Existing Project", then scheduled): Porto Matrouh, 1,091 activities and 1,119 resource
assignments. 29 activities and 47 assignments updated from a made-up report. All 608 updated values and 17,072 untouched values are the same in P6's
export, including 4 figures typed in on the Hours sheet (`tests/p6_resources.py`).

P6 also shortened the original duration of 29 activities (26 of them untouched by the tool). 28 were checked: their stored durations counted Fridays, which this
project's calendar has as days off. So one activity reads 85.7% complete in P6, not the reported 88%. `verify.py` now lists such changes.

## What hasn't been tested
One project's real site reports together with its own P6 schedule. The large test uses real schedules, but the reports were written from the next
month's real data. Expect more questions with real reports.
