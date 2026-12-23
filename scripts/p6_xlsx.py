"""Write one P6 spreadsheet-import file: TASK sheet (field names, labels, rows) + the USERDATA sheet P6 exports carry."""
import re

import openpyxl

STATUS = {"TK_NotStart": "Not Started", "TK_Active": "In Progress", "TK_Complete": "Completed"}


def write_remaining(path, rows, units="day"):
    """rows = [(code, remaining hours, hours per day, expected finish)]. P6 reads the number in the unit the user's P6 shows
    durations in (Edit > User Preferences > Time Units), whatever the column or USERDATA says: 11.2 h came in as 11.2 days."""
    write(path, ["task_code", "remain_drtn_hr_cnt", "expect_end_date"],
          ["Activity ID", f"Remaining Duration({units[0]})", "Expected Finish"],
          [[c, None if h is None else round(h / (hpd if units == "day" else 1), 4), ef] for c, h, hpd, ef in rows], units)


def write(path, fields, labels, rows, units="day"):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "TASK"
    ws.append(fields)
    ws.append(labels)
    for r in rows:
        ws.append([STATUS.get(v, v) if isinstance(v, str) else v for v in r])
    for row in ws.iter_rows(min_row=3):
        for c in row:
            if c.is_date:
                c.number_format = "dd/mm/yyyy"
    ud = wb.create_sheet("USERDATA")
    ud.append(["user_data"])
    ud.append(["UserSettings Do Not Edit"])
    ud.append([f"DurationQtyType={'QT_Day' if units == 'day' else 'QT_Hour'}\nShowAsPercentage=0\nSmallScaleQtyType=QT_Hour\nDateFormat=dd/mm/yyyy\nCurrencyFormat=US Dollar\n"])
    wb.save(path)


def day_times(clndr_data):
    """(first work start, last work finish) in a P6 calendar as (h, m); 08:00-17:00 if it can't be read."""
    s, f = re.findall(r"s\|(\d\d):(\d\d)", clndr_data or ""), re.findall(r"f\|(\d\d):(\d\d)", clndr_data or "")
    if not s or not f:
        return (8, 0), (17, 0)
    return tuple(map(int, min(s))), tuple(map(int, max(f)))


def at(d, hm):
    """A report date has no time. Midnight would finish the activity a day early, so use the calendar's hour."""
    return d.replace(hour=hm[0], minute=hm[1]) if d and not (d.hour or d.minute) else d
