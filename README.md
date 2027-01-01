# NagarSetu

> **Turning scattered complaints into verified solutions.**  
> Built for **Hack Uttar Pradesh** by **Team Nirvana** (Shruti Tiwari).

An AI-assisted civic grievance portal for tier-2 and tier-3 cities. It merges duplicate nearby complaints into one ticket, validates photos at reporting and repair stages, and lets original reporters vote to close or reopen the ticket.

## Key Features
- **Multilingual Intake:** 3-step mobile-friendly form with Hindi/English toggle, voice input, and map pin (no app or login needed).
- **Smart Clustering:** Uses Gemini & `gemini-embedding-001` to merge reports only when:  
  `same category ∧ distance ≤ 100 m ∧ similarity ≥ 0.85`
- **Priority Triage:** Ranks open clusters by report count and severity instead of first-come, first-served. Uncertain severity is flagged for officer review.
- **Proof-Based Closure:** Officers upload an "after" photo for AI comparison; reporters then vote **Fixed** or **Not Fixed**.

## Tech Stack
- **Backend:** Python, FastAPI, Pydantic, SQLAlchemy, SQLite
- **AI:** Google Gemini API, `gemini-embedding-001`
- **Frontend:** HTML, CSS, JavaScript, Leaflet, OpenStreetMap, Browser Speech Recognition

## Quick Start

### Prerequisites
- Python 3.10+
- [Google Gemini API Key](https://aistudio.google.com/)

### Setup & Run (Windows PowerShell)
```powershell
git clone [https://github.com/](https://github.com/)<your-username>/HackUP.git
cd HackUP\aintegration

python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt

Copy-Item .env.example .env
# Edit .env and add your GEMINI_API_KEY, GOVERNMENT_PASSWORD_HASH, and SESSION_SECRET

uvicorn main:app --reload



## Project Structure
HackUP/
└── aintegration/
    ├── main.py                  # FastAPI entry point & route mounting
    ├── .env.example             # Environment variable template
    ├── requirements.txt         # Python dependencies
    ├── routes/
    │   ├── auth.py              # Officer session authentication
    │   ├── clusters.py          # Public & admin cluster endpoints
    │   └── reports.py           # Report submission & verification routes
    ├── services/                # AI & business logic
    │   ├── embedding_service.py # Vector embeddings (gemini-embedding-001)
    │   ├── escalation_service.py
    │   ├── intake_service.py
    │   ├── priority_service.py
    │   ├── proximity_service.py
    │   ├── repair_verification_service.py
    │   ├── summary_service.py
    │   ├── translation_service.py
    │   └── vision_service.py
    └── static/                  # Frontend (HTML, CSS, JS, Leaflet)
        ├── index.html           # Home / open problems map
        ├── report.html          # 3-step citizen report form
        ├── government.html      # Officer dashboard & login
        ├── home.js
        ├── report.js
        ├── government.js
        └── shared.js
