from fastapi import Depends, FastAPI, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import router as auth_router
from app.api.funcionarios import router as funcionarios_router
from app.api.pedidos import router as pedidos_router
from app.api.produtos import router as produtos_router

app = FastAPI(title="Raízes do Nordeste API")

app.include_router(auth_router, prefix="/api")
app.include_router(funcionarios_router, prefix="/api")
app.include_router(produtos_router, prefix="/api")
app.include_router(pedidos_router, prefix="/api")


@app.get("/")
def inicio():
    return {"mensagem": "API Raízes do Nordeste está funcionando"}
