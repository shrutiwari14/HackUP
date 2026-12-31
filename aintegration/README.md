# SIH26-Problem2Impact
SIH 2026 PS43: AI-powered platform connecting societal challenges with universities, industry and solution teams.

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

- Report: `http://127.0.0.1:8000/`
- Track: `http://127.0.0.1:8000/track`
- Government: `http://127.0.0.1:8000/government`
