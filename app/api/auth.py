import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.database import get_db
from app.infrastructure.models import FuncionarioUnidade, Usuario
from app.infrastructure.security import (
    create_access_token,
    decode_access_token,
    verify_password,
)


router = APIRouter()
bearer_scheme = HTTPBearer(auto_error=False)


class LoginRequest(BaseModel):
    email: str
    senha: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str


def obter_usuario_autenticado(
    credenciais: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
):
    erro = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Token ausente ou inválido.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if credenciais is None:
        raise erro

    try:
        payload = decode_access_token(credenciais.credentials)
        usuario_id = int(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
        raise erro

    usuario = db.get(Usuario, usuario_id)

    if usuario is None or not usuario.ativo:
        raise erro

    return usuario


def exigir_perfil(*perfis_permitidos: str):
    perfis = {perfil.upper() for perfil in perfis_permitidos}

    def verificar_perfil(
        unidade_id: int,
        usuario: Usuario = Depends(obter_usuario_autenticado),
        db: Session = Depends(get_db),
    ):
        vinculo = db.scalar(
            select(FuncionarioUnidade).where(
                FuncionarioUnidade.usuario_id == usuario.id,
                FuncionarioUnidade.unidade_id == unidade_id,
                FuncionarioUnidade.perfil.in_(perfis),
            )
        )

        if vinculo is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Perfil sem permissao para esta operacao nesta unidade.",
            )

        return usuario

    return verificar_perfil


@router.post("/auth/login", response_model=TokenResponse)
def login(dados: LoginRequest, db: Session = Depends(get_db)):
    usuario = db.scalar(
        select(Usuario).where(Usuario.email == dados.email)
    )

    if (
        usuario is None
        or not usuario.ativo
        or not verify_password(dados.senha, usuario.senha_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email ou senha inválidos.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = create_access_token(subject=str(usuario.id))

    return TokenResponse(
        access_token=token,
        token_type="bearer",
    )


@router.get("/auth/me")
def consultar_usuario_atual(
    usuario: Usuario = Depends(obter_usuario_autenticado),
):
    return {
        "id": usuario.id,
        "nome": usuario.nome,
        "email": usuario.email,
    }