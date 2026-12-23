# Learning note: how a P6 progress update is really done

Written Dec 21 2026, before building. Sources are linked. Where a source is a vendor or forum, it says so.

---

## 1. The cycle in one picture

```
site reports come in  ->  planner matches them to activities  ->  enters status in P6
      ->  moves data date  ->  F9 (schedule)  ->  checks results  ->  narrative + submission
```

- Oracle's own loop: enter status, move the data date, recalculate, then analyse. Back up the schedule first ([Tensix](https://tensix.com/updating-activities-in-primavera-p6/), [Oracle: The Update Process](https://docs.oracle.com/cd/F88968_01/English/User_Guides/p6_pro_user/62484.htm)).
- How often: weekly, fortnightly or monthly. Set by the contract. Government contracts usually ask for monthly, sent within 5 working days of the period end ([GSAM 552.236-151](https://www.acquisition.gov/gsam/552.236-151), [NPS](https://home.nps.gov/dscw/con_schedupdates.htm)). The number of cycles depends on project length and frequency, so "12 to 20 per project" is not a rule.
- Data date: the "as of" date. Everything before it is the past (actuals). Everything after it is the forecast. Oracle suggests using the business day after the period ends ([Oracle Primavera Cloud](https://www.oracle.com/ce-help/primavera-cloud/primavera-cloud-getting-started-schedulers/managing-your-schedule/)).

## 2. Where the inputs come from

There's no single format. A planner usually gets a mix of:
- Subcontractor Excel sheets: task, status, % complete, sometimes photos. Their own task names, not P6 IDs ([Fuzen template](https://www.fuzen.io/posts/construction-progress-report-template-2026), [Mastt](https://www.mastt.com/resources/construction-progress-report-template)).
- Weekly progress meeting minutes and marked-up lookahead printouts (from the P6 export to Excel) ([ScheduleReader](https://www.schedulereader.com/?p=3746)).
- Daily reports, procurement registers (delivery dates), RFIs and inspections.
- Quantity-based progress, for example "installed 340 m of 600 m". FMI-style earned hours work this way ([Mastt](https://www.mastt.com/resources/construction-progress-report-template)).

Good report practice: measure the same way every period and show the change this period, not only the running total (same sources).

What the tool must handle: different names, missing IDs, cumulative vs this-period values, quantities instead of %, and two sources describing the same activity.

## 3. The status fields (the core of the job)

For each activity the planner sets:

| Field | Meaning | Rules |
|---|---|---|
| Actual Start | the day work really began | must be on or before the data date |
| Actual Finish | the day work really ended | must be on or before the data date. Once set, the activity is complete and its remaining duration is 0 |
| % Complete | progress | its meaning depends on the % Complete Type (below) |
| Remaining Duration | working time left | the forecast. P6 doesn't know it unless someone enters it |
| Expected Finish | optional | P6 works out the remaining duration from this date |
| Suspend / Resume | work stopped and restarted | there's a gap in between |

### % Complete Type: the one that trips people up
([Oracle: Percent Complete columns](https://docs.oracle.com/cd/F51301_01/p6help/en/47228.htm))
- Duration: P6 always calculates it from planned and remaining duration. If you type 90%, P6 works out the remaining duration from that.
- Physical: you type the %, and P6 does not change the remaining duration. If the planner forgets to update the remaining duration, the forecast is wrong ([Scribd guide, third-party](https://www.scribd.com/document/467952976/percent-complete-type)).
- Units: calculated from actual and remaining units. It doesn't set the remaining duration either.

So: 60% complete does not mean 40% of the duration is left. GAO says recording progress only as % complete is not recommended. A realistic remaining duration should be estimated from the physical work left ([GAO Statusing Progress](https://gaoinnovations.gov/schedule-guide/statusing-progress.html), [GAO Best Practice 9](https://gaoinnovations.gov/schedule-guide/best-practice-9---updating-the-schedule-using-actual-progress-and-logic.html)).

## 4. Out-of-sequence progress and the scheduling options

Out of sequence means an activity started before its predecessor finished. When you press F9, P6 handles it in one of three ways ([Tensix](https://tensix.com/options-for-handling-out-of-sequence-progress-in-primavera-p6/), [projectcontrolsonline](https://projectcontrolsonline.com/blogs/13-category1/680-how-does-retained-logic-progress-override-and-actual-dates-in-scheduling-options-work)):
- Retained Logic: the remaining work waits for the predecessor to finish. This is the most common choice and owners often require it.
- Progress Override: the link is ignored, and the remaining work carries on straight away. The finish date comes out earlier.
- Actual Dates: the out-of-sequence work is accepted, but the link is honoured going forward. This can give odd negative float.

GAO: whichever option you use, out-of-sequence progress weakens the schedule and should be fixed, for example by changing the logic ([GAO Out-of-Sequence Logic](https://gaoinnovations.gov/schedule-guide/out-of-sequence-logic.html)).

For us: the forecast dates depend on this setting. We should not calculate new dates ourselves and present them as P6's. We give P6 the status data and P6 recalculates. If we preview dates, we must say which option we used.

## 5. Getting status into P6

- Excel import: P6 Professional can update existing activities from XLSX. The column names must match P6's field names. Columns marked with an asterisk in the export are calculated and are ignored on import ([Oracle XLSX data map](https://docs.oracle.com/cd/F25600_01/English/Mapping_and_Schema/xlsx_import_export_data_map/97841.htm), [Oracle: modifying an XLS file](https://docs.oracle.com/cd/F25600_01/English/admin/p6_pro_importing_exporting/modifying_data_in_an_xls_file.htm)).
- Field names: Actual Start `act_start_date`, Actual Finish `act_end_date`, Remaining Duration `remain_drtn_hr_cnt` (hours).
- You cannot update % complete and remaining duration in the same import. Do two passes ([Oracle: modify units, costs, duration and % fields](https://docs.oracle.com/cd/F25600_01/English/admin/p6_pro_importing_exporting/modify_units,_costs,_duration,_and_percent_complete_fields.htm)).
- On a completed activity, remaining values are ignored. In Primavera Cloud CSV import, a % complete without an actual date is dropped ([Oracle Cloud CSV](https://docs.oracle.com/cd/F37375_01/help/user/en/10297313.htm)).
- Users report imported actual dates not sticking and needing a second import ([Planning Planet](https://planningplanet.com/comment/98234)).
- Other ways in: an XER with the TASK table edited, or P6's API. Editing an XER does not recalculate anything. It still needs F9 in P6.
- Store Period Performance: saves "this period" actuals (cost and units) for earned value, then resets them. This is a separate step, used only on cost- or resource-loaded jobs ([Oracle](https://docs.oracle.com/cd/F74771_01/client_help/en_US/store_period_performance.htm)).

## 6. What goes wrong in real updates (the checks we automate)

From GAO, SmartPM (vendor), Procore and Deltek (vendors):
1. Actual dates after the data date ("future actuals") ([GAO verifying status](https://gaoinnovations.gov/schedule-guide/verifying-status-updates-and-schedule-integrity.html), [Procore](https://support.procore.com/products/online/user-guide/project-level/scheduling/tutorials/verify-progress-and-actuals)).
2. Backdated actuals: a new actual date before the previous data date, so last period's report was wrong or the date is being rewritten ([SmartPM](https://smartpm.com/blog/5-signs-for-your-project-schedule)).
3. Actuals changed after they were recorded (SmartPM).
4. Activities that should have started by the data date but have no actual start. GAO found 30 of these in one audit (GAO).
5. Progress and dates disagree: 0% with an actual start, 100% with no actual finish, finish before start (Procore).
5b. A % complete or remaining duration going the wrong way: % drops, or remaining duration grows with no explanation (SmartPM).
6. Out-of-sequence progress: the predecessor isn't started or finished but the successor has progress. Deltek's importer refuses it unless allowed ([Deltek PMCompass](https://help.deltek.com/Product/PMCompass/8.5/GA/import_schedule_progress_errors.htm)).
7. Remaining duration not re-estimated: it's left at the original duration minus elapsed time while the % says otherwise (GAO).

## 7. What gets submitted

Spec section 01 32 16 (or the agency equivalent) sets it out. It usually includes ([Mass.gov narrative template](https://www.mass.gov/doc/attachment-g-toolkit-progress-update-narrative-template-dbb-type-ab/download), [Navy monthly checklist 2025](https://stg.wbdg.org/FFC/NAVGRAPH/01%2032%2017.00%2020_Contractor_Monthly_Update_Schedule_Review_Checklist_2025.pdf), [GAO narrative](https://gaoinnovations.gov/schedule-guide/schedule-narrative.html)):
- the native file (XER),
- a narrative: planned vs actual, variances, the critical path, the forecast for next period,
- a list of activities added, deleted or changed, with reasons,
- if completion now forecasts later than the contract date, an explanation.

Our schedule-narrative and schedule-review tools already do the "what changed" and "metrics" parts.

---

## 8. What this means for the build

The planner's real time goes into sections 2, 3 and 6: matching messy reports, deciding remaining durations, and catching errors. That's what v1 automates.

v1 scope:
- In: last update XER, the new data date, and one or more progress reports (Excel/CSV; free text later).
- Match: by activity ID first, then by name, WBS, location and trade. Each match gets a confidence level. Weak matches go to the planner and are never applied silently.
- Combine: if several sources cover one activity, use the latest. Conflicts are shown with both values and both sources.
- Check: all 7 checks in section 6, against both the report and last period's XER.
- Remaining duration: use the reported value or expected finish if given. Otherwise flag it as "needs forecast" and show a suggestion with the method stated (for example, rate so far). Never apply it silently.
- Out: a P6 import workbook (two sheets, for the two passes), an exceptions register, questions for the planner, and a change log.
- Never: write forecast dates as if P6 had calculated them. P6 does the F9.

How we prove it: the DSLIB real projects (79 folders, each with a baseline and monthly updates from real tracked progress). For update N to N+1: make messy site reports from N+1's real status, run the tool on N plus those reports, and score how closely the import rebuilds N+1's real status fields. We also plant known errors and check every one is caught.

Still unknown (ask a planner when we can): how much the remaining-duration estimate is judgement vs formula in practice, and which report formats are most common on real jobs.
