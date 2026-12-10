# SEM-4-TT: IPM Sem 4 classes calendar

A subscribable calendar of IPM Sem 4 classes that stays in sync with the "Dynamic tt" Google Sheet.

**Subscribe link:** https://batmanhalfpants1.github.io/SEM-4-TT/ipm-classes.ics

Each class shows as `Course - S<class no.> - <faculty surname>` with the venue, and the event notes hold the faculty name, course code and "Class n of total".

## Colours

- The combined calendar puts a colour square in front of each subject's class titles (Strategic Management 🟥, Financial Management 🟩, IT for Managers 🟦, HR Management 🟪, Operations 🟧, Business Research Methods 🟨, Industry and Economic Analysis 🟫, Sales and Negotiation ⬛).
- iPhone colours a whole calendar one colour, so for coloured blocks there is also one feed per subject (`docs/ipm-<code>.ics`, e.g. `ipm-nmd.ics`). Subscribe to those instead of the combined calendar, not as well. The subscribe buttons are on the Pages site.
- Colours and squares live in `courses.json`.

## Add it on iPhone

1. Open this page on your iPhone and tap `webcal://batmanhalfpants1.github.io/SEM-4-TT/ipm-classes.ics`, then tap Subscribe.
   Or: Calendar app > Calendars (bottom) > Add Calendar > Add Subscription Calendar, then paste the https link above.
2. Make sure the calendar is ticked in the Calendars list.
3. Optional, for faster updates: Settings > Apps > Calendar > Calendar Accounts > Fetch New Data > set to "Every 15 minutes".

## How the sync works

- `.github/workflows/sync.yml` runs every 15 minutes, reads the sheet's CSV export, and runs `build_ics.py`.
- `build_ics.py` rewrites `docs/ipm-classes.ics` and the per-subject feeds. If nothing changed, nothing is committed.
- GitHub Pages serves the `docs/` folder on the `main` branch.
- GitHub can pause scheduled workflows in a repo with no activity for 60 days. If that ever happens, open the Actions tab and re-enable the workflow.

## Editing

- Faculty names, course codes, credits, class totals and the venue live in `courses.json`.
- A course that is not listed there still appears on the calendar, just without faculty details. The workflow log shows an "unknown course" warning.
- Run it by hand: `python build_ics.py` (live sheet) or `python build_ics.py --csv timetable.csv` (a local export).
