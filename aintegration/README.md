# NagarSetu
Citizen grievance portal for tier-2 and tier-3 cities.

## Run

```powershell
cd C:\Users\pc\HackUP\aintegration
.\venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
.\venv\Scripts\python.exe -m uvicorn main:app --reload
```

Set real Gemini, government and session values in `.env`. Never commit `.env`.

Generate a government password hash:

```powershell
.\venv\Scripts\python.exe generate_password_hash.py "choose-a-password"
```

Put the printed value in `GOVERNMENT_PASSWORD_HASH`, set `GOVERNMENT_USERNAME`,
and set `SESSION_SECRET` to a random secret.

## Pages

- Home: `http://127.0.0.1:8000/`
- Report: `http://127.0.0.1:8000/report`
- Track: `http://127.0.0.1:8000/track`
- Government: `http://127.0.0.1:8000/government`

## Intake, priorities and deadlines

The report form can request an AI category/severity suggestion. Citizens may
choose a different category; severity corrections are available only in the
authenticated government dashboard. The report-time AI result remains subject
to review when confidence is low or an AI step fails.

Ticket deadlines are in `config.py` (`CATEGORY_DEADLINE_HOURS`): pothole and
streetlight 72 hours, garbage 48, water 24, fallen tree and traffic 12, and
other 168. Overdue and no-response tickets appear in the senior-officer queue.
The optional OpenStreetMap proximity check increases priority for nearby
schools/hospitals; if Overpass is unavailable, intake continues without that
factor.

Run the mocked regression tests with:

```powershell
.\venv\Scripts\python.exe -m pytest tests -q
```
