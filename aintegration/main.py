from fastapi import FastAPI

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