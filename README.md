# Does the Old Fix Still Apply?
Change-Evidence Gating of Historical Incident Resolutions across Software Releases.

## Setup
1. `py -3.11 -m venv .venv`
2. `.\.venv\Scripts\Activate.ps1`
3. `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`

## Run
- Backend: `.\.venv\Scripts\python.exe -m uvicorn backend.api.main:app --reload`
- Frontend: `.\.venv\Scripts\python.exe -m streamlit run frontend/app.py`
- Tests: `.\.venv\Scripts\python.exe -m pytest`