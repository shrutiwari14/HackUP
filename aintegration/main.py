from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from database import create_database
from routes.auth import router as auth_router
from routes.clusters import router as clusters_router
from routes.reports import router as reports_router

app = FastAPI(title="Citizen Grievance Portal")


@app.on_event("startup")
def on_startup() -> None:
    create_database()


app.include_router(reports_router)
app.include_router(clusters_router)
app.include_router(auth_router)

base_dir = Path(__file__).resolve().parent
app.mount("/static", StaticFiles(directory=base_dir / "static"), name="static")
app.mount("/uploads", StaticFiles(directory=base_dir / "uploads"), name="uploads")


@app.get("/")
async def home_page():
    return FileResponse(base_dir / "static" / "index.html")


@app.get("/report")
async def report_page():
    return FileResponse(base_dir / "static" / "report.html")


@app.get("/track")
async def track_page():
    return FileResponse(base_dir / "static" / "track.html")


@app.get("/government")
async def government_page():
    return FileResponse(base_dir / "static" / "government.html")