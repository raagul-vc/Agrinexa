# AgriNexa – AI-Powered Oil Palm Plantation Intelligence Platform

Independent project. Does not modify Palm AI, ALM AI, `Palmvision ai` or any other existing folder.

Current scope: **Feature 1 – Pollination Intelligence – complete as a working prototype** (inflorescence detection &
counting, field census, expert review, weather, block map). Start: double-click `start.bat`. Back up: `backup.bat`.
Read first: `docs/USER_GUIDE.md`, `docs/FEATURE1_COMPLETION_REPORT.md`, `docs/PROGRESS.md`.

```
app/backend/agrinexa/   FastAPI backend (shared platform core + feature1 router)
app/web/                React + TypeScript web app (npm run build -> dist/, served at http://127.0.0.1:8600)
app/scripts/manage.py   admin CLI (users, estates, blocks)
ml/feature1/            dataset build, training, evaluation, video counting
tools/                  dataset audit, review kit, end-to-end test
tests/                  unit + API tests (pytest)
docs/                   phase reports - start with docs/PROGRESS.md
reports/                measured outputs of every phase
```

Heavy data, Python environment, model runs and the app database live outside OneDrive in `C:\AgriNexaData\`.
Raw datasets are read in place and never edited. How to run: `docs/phase5_app_report.md` §5.
