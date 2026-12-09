from fastapi import FastAPI
from session import Base, engine
from routes import router

# Créer toutes les tables au démarrage
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Performance Monitor Agent",
    description="MLOps Agent — surveille les performances des modèles IA",
    version="1.0.0"
)

app.include_router(router)