from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import exigir_perfil
from app.infrastructure.database import get_db
from app.infrastructure.models import Produto, ProdutoUnidade, Usuario


router = APIRouter()


@router.get("/unidades/{unidade_id}/produtos")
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