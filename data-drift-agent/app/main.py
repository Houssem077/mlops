from fastapi import FastAPI
from app.database import Base, engine
from app.router import router
from app.config import settings

# Crée les tables au démarrage (pour le dev/PFE — en prod on utiliserait Alembic)
Base.metadata.create_all(bind=engine)

app = FastAPI(title=settings.app_name)
app.include_router(router)

@app.get("/health")
def health():
    return {"status": "ok", "agent": settings.app_name}