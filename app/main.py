from fastapi import Depends, FastAPI, HTTPException, status
from decimal import Decimal
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.database import get_db
from app.infrastructure.models import (
    FuncionarioUnidade,
    ItemPedido,
    Pedido,
    Produto,
    ProdutoUnidade,
    StatusPedido,
    Unidade,
    Usuario,
)
from app.infrastructure.security import create_access_token, verify_password

import jwt
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from app.infrastructure.security import decode_access_token


app = FastAPI(title="Raízes do Nordeste API")

bearer_scheme = HTTPBearer(auto_error=False)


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


class LoginRequest(BaseModel):
    email: str
    senha: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str

class ItemPedidoRequest(BaseModel):
    produto_unidade_id: int = Field(gt=0)
    quantidade: int = Field(gt=0)


class PedidoRequest(BaseModel):
    itens: list[ItemPedidoRequest] = Field(min_length=1)

@app.get("/")
def inicio():
    return {"mensagem": "API Raízes do Nordeste está funcionando"}


@app.post("/auth/login", response_model=TokenResponse)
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

@app.get("/auth/me")
def consultar_usuario_atual(
    usuario: Usuario = Depends(obter_usuario_autenticado),
):
    return {
        "id": usuario.id,
        "nome": usuario.nome,
        "email": usuario.email,
    }

@app.get("/unidades/{unidade_id}/funcionarios")
def listar_funcionarios(
    unidade_id: int,
    db: Session = Depends(get_db),
    usuario_autorizado: Usuario = Depends(exigir_perfil("GERENTE")),
):
    resultados = db.execute(
        select(FuncionarioUnidade, Usuario)
        .join(Usuario, Usuario.id == FuncionarioUnidade.usuario_id)
        .where(FuncionarioUnidade.unidade_id == unidade_id)
        .order_by(Usuario.nome)
    ).all()

    return {
        "unidade_id": unidade_id,
        "funcionarios": [
            {
                "usuario_id": usuario.id,
                "nome": usuario.nome,
                "email": usuario.email,
                "perfil": funcionario.perfil,
            }
            for funcionario, usuario in resultados
        ],
    }

@app.get("/unidades/{unidade_id}/produtos")
def listar_produtos(
    unidade_id: int,
    db: Session = Depends(get_db),
    usuario_autorizado: Usuario = Depends(
        exigir_perfil("GERENTE", "ATENDENTE", "COZINHA")
    ),
):
    resultados = db.execute(
        select(ProdutoUnidade, Produto)
        .join(Produto, Produto.id == ProdutoUnidade.produto_id)
        .where(
            ProdutoUnidade.unidade_id == unidade_id,
            ProdutoUnidade.status == "ATIVO",
            Produto.ativo.is_(True),
        )
        .order_by(Produto.nome)
    ).all()

    return {
        "unidade_id": unidade_id,
        "produtos": [
            {
                "produto_id": produto.id,
                "produto_unidade_id": produto_unidade.id,
                "nome": produto.nome,
                "descricao": produto.descricao,
                "preco": produto_unidade.preco,
            }
            for produto_unidade, produto in resultados
        ],
    }

@app.post("/unidades/{unidade_id}/pedidos", status_code=201)
def criar_pedido(
    unidade_id: int,
    dados: PedidoRequest,
    db: Session = Depends(get_db),
    usuario_autorizado: Usuario = Depends(
        exigir_perfil("GERENTE", "ATENDENTE")
    ),
):
    unidade = db.get(Unidade, unidade_id)

    if unidade is None or unidade.status != "ATIVA":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Unidade nao encontrada ou inativa.",
        )

    itens_validados = []
    total = Decimal("0.00")

    for item in dados.itens:
        resultado = db.execute(
            select(ProdutoUnidade, Produto)
            .join(Produto, Produto.id == ProdutoUnidade.produto_id)
            .where(
                ProdutoUnidade.id == item.produto_unidade_id,
                ProdutoUnidade.unidade_id == unidade_id,
            )
        ).first()

        if resultado is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"O produto vinculado {item.produto_unidade_id} "
                    "nao pertence a esta unidade."
                ),
            )

        produto_unidade, produto = resultado

        if produto_unidade.status != "ATIVO" or not produto.ativo:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"O produto {produto.nome} nao esta ativo.",
            )

        total += produto_unidade.preco * item.quantidade
        itens_validados.append(
            {
                "produto_unidade": produto_unidade,
                "produto": produto,
                "quantidade": item.quantidade,
            }
        )

    pedido = Pedido(
        unidade_id=unidade_id,
        canal_pedido="BALCAO",
        modalidade="RETIRADA",
        status=StatusPedido.AGUARDANDO_PAGAMENTO,
        total=total,
    )
    db.add(pedido)

    try:
        db.flush()

        for item in itens_validados:
            db.add(
                ItemPedido(
                    pedido_id=pedido.id,
                    produto_unidade_id=item["produto_unidade"].id,
                    nome_produto=item["produto"].nome,
                    quantidade=item["quantidade"],
                    preco_unitario=item["produto_unidade"].preco,
                )
            )

        db.commit()
        db.refresh(pedido)
    except Exception:
        db.rollback()
        raise

    return {
        "pedido_id": pedido.id,
        "unidade_id": unidade_id,
        "canal_pedido": pedido.canal_pedido,
        "modalidade": pedido.modalidade,
        "status": pedido.status.value,
        "total": pedido.total,
        "itens": [
            {
                "produto_unidade_id": item["produto_unidade"].id,
                "nome": item["produto"].nome,
                "quantidade": item["quantidade"],
                "preco_unitario": item["produto_unidade"].preco,
            }
            for item in itens_validados
        ],
    }
