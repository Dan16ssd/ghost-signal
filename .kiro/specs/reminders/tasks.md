# Tasks: dose time parsing
- [x] 1. English time rules with unit tests
- [x] 2. Property test across time zones (it found a daylight-saving bug, now fixed)
- [x] 3. AI time reading for other languages (`tests/test_reminders.py`, fake AI; now in `meds.py`)
- [x] 4. One-off REMIND command, REMIND LIST / DEL and delivery loop (built early; removed in task 5)
- [x] 5. Narrowed to medicine care: removed REMIND and the one-off reminder loop; only dose time parsing for MEDS remains