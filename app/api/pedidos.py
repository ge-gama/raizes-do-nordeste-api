from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import exigir_perfil
from app.infrastructure.database import get_db
from app.infrastructure.models import (
    Pedido,
    StatusPedido,
    Usuario,
)

from app.application.pedidos import (
    EstoqueInsuficiente,
    EstoqueNaoCadastrado,
    ProdutoInativo,
    ProdutoNaoPertenceUnidade,
    UnidadeIndisponivel,
    criar_pedido as criar_pedido_use_case,
    EstoquePagamentoInsuficiente,
    EstoquePagamentoNaoCadastrado,
    PedidoNaoAguardandoPagamento,
    PedidoPagamentoNaoEncontrado,
    PedidoSemItens,
    processar_pagamento as processar_pagamento_use_case,
    PagamentoNaoAprovado,
    PedidoNaoConfirmado,
    PedidoPreparoNaoEncontrado,
    PedidoPreparoSemItens,
    ReservaEstoqueInsuficiente,
    iniciar_preparo as iniciar_preparo_use_case,
    ErroCancelamentoPedido,
    PedidoCancelamentoNaoEncontrado,
    cancelar_pedido as cancelar_pedido_use_case,
    CanalPedidoInvalido,
)


router = APIRouter()


class ItemPedidoRequest(BaseModel):
    produto_unidade_id: int = Field(gt=0)
    quantidade: int = Field(gt=0)

class PedidoRequest(BaseModel):
    canal_pedido: str = Field(alias="canalPedido")
    itens: list[ItemPedidoRequest] = Field(min_length=1)

class CancelamentoResponse(BaseModel):
    pedido_id: int
    status_pedido: str
    status_pagamento: str | None
    mensagem: str


@router.post(
    "/unidades/{unidade_id}/pedidos",
    status_code=201,
    responses={
        404: {
            "description": "Unidade não encontrada ou inativa.",
        },
        409: {
            "description": (
                "Não há estoque cadastrado ou a quantidade disponível "
                "é insuficiente."
            ),
        },
    },
)
def criar_pedido(
    unidade_id: int,
    dados: PedidoRequest,
    db: Session = Depends(get_db),
    usuario_autorizado: Usuario = Depends(
        exigir_perfil("GERENTE", "ATENDENTE")
    ),
):
    try:
        return criar_pedido_use_case(
            db=db,
            unidade_id=unidade_id,
            canal_pedido=dados.canal_pedido,
            itens=[
                (item.produto_unidade_id, item.quantidade)
                for item in dados.itens
            ],
        )
    except UnidadeIndisponivel as erro:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(erro),
        ) from erro
    except (CanalPedidoInvalido, ProdutoNaoPertenceUnidade, ProdutoInativo) as erro:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(erro),
        ) from erro
    except (EstoqueNaoCadastrado, EstoqueInsuficiente) as erro:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(erro),
        ) from erro


@router.post(
    "/unidades/{unidade_id}/pedidos/{pedido_id}/pagamentos",
    status_code=201,
    responses={
        404: {
            "description": "Pedido não encontrado nesta unidade.",
        },
        409: {
            "description": (
                "Pedido não está aguardando pagamento, não possui itens, "
                "ou não há estoque cadastrado ou suficiente."
            ),
        },
    },
)
def processar_pagamento(
    unidade_id: int,
    pedido_id: int,
    db: Session = Depends(get_db),
    usuario_autorizado: Usuario = Depends(
        exigir_perfil("GERENTE", "ATENDENTE")
    ),
):
    try:
        return processar_pagamento_use_case(
            db=db,
            unidade_id=unidade_id,
            pedido_id=pedido_id,
        )
    except PedidoPagamentoNaoEncontrado as erro:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(erro),
        ) from erro
    except (
            PedidoNaoAguardandoPagamento,
            PedidoSemItens,
            EstoquePagamentoNaoCadastrado,
            EstoquePagamentoInsuficiente,
    ) as erro:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(erro),
        ) from erro

@router.post(
    "/unidades/{unidade_id}/pedidos/{pedido_id}/preparar",
    responses={
        404: {
            "description": "Pedido não encontrado nesta unidade.",
        },
        409: {
            "description": (
                "Pedido não está confirmado, não possui pagamento aprovado "
                "ou itens, ou a reserva de estoque está insuficiente."
            ),
        },
    },
)
def iniciar_preparo(
    unidade_id: int,
    pedido_id: int,
    db: Session = Depends(get_db),
    usuario_autorizado: Usuario = Depends(
        exigir_perfil("GERENTE", "COZINHA")
    ),
):
    try:
        return iniciar_preparo_use_case(
            db=db,
            unidade_id=unidade_id,
            pedido_id=pedido_id,
        )
    except PedidoPreparoNaoEncontrado as erro:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(erro),
        ) from erro
    except (
            PedidoNaoConfirmado,
            PagamentoNaoAprovado,
            PedidoPreparoSemItens,
            ReservaEstoqueInsuficiente,
    ) as erro:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(erro),
        ) from erro


@router.post(
    "/unidades/{unidade_id}/pedidos/{pedido_id}/pronto",
    responses={
        404: {
            "description": "Pedido não encontrado nesta unidade.",
        },
        409: {
            "description": "Somente pedidos em preparo podem ser marcados como prontos.",
        },
    },
)
def marcar_pedido_pronto(
    unidade_id: int,
    pedido_id: int,
    db: Session = Depends(get_db),
    usuario_autorizado: Usuario = Depends(
        exigir_perfil("GERENTE", "COZINHA")
    ),
):
    pedido = db.get(Pedido, pedido_id)

    if pedido is None or pedido.unidade_id != unidade_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pedido nao encontrado nesta unidade.",
        )

    if pedido.status != StatusPedido.EM_PREPARO:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Somente pedidos em preparo podem ser marcados como prontos.",
        )

    pedido.status = StatusPedido.PRONTO
    db.commit()
    db.refresh(pedido)

    return {
        "pedido_id": pedido.id,
        "status": pedido.status.value,
        "mensagem": "Pedido marcado como pronto.",
    }

@router.post(
    "/unidades/{unidade_id}/pedidos/{pedido_id}/finalizar",
    responses={
        404: {
            "description": "Pedido não encontrado nesta unidade.",
        },
        409: {
            "description": "Somente pedidos prontos podem ser finalizados.",
        },
    },
)
def finalizar_pedido(
    unidade_id: int,
    pedido_id: int,
    db: Session = Depends(get_db),
    usuario_autorizado: Usuario = Depends(
        exigir_perfil("GERENTE", "ATENDENTE")
    ),
):
    pedido = db.get(Pedido, pedido_id)

    if pedido is None or pedido.unidade_id != unidade_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pedido nao encontrado nesta unidade.",
        )

    if pedido.status != StatusPedido.PRONTO:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Somente pedidos prontos podem ser finalizados.",
        )

    pedido.status = StatusPedido.FINALIZADO
    db.commit()
    db.refresh(pedido)

    return {
        "pedido_id": pedido.id,
        "status": pedido.status.value,
        "mensagem": "Pedido finalizado.",
    }

@router.post(
    "/unidades/{unidade_id}/pedidos/{pedido_id}/cancelar",
    response_model=CancelamentoResponse,
    responses={
        200: {
            "description": "Pedido cancelado.",
            "content": {
                "application/json": {
                    "example": {
                        "pedido_id": 7,
                        "status_pedido": "CANCELADO",
                        "status_pagamento": None,
                        "mensagem": (
                            "Pedido cancelado. O estorno, se aplicável, "
                            "e simulado."
                        ),
                    }
                }
            },
        },
        404: {
            "description": "Pedido não encontrado nesta unidade.",
        },
        409: {
            "description": (
                "Pedido não pode ser cancelado no estado atual "
                "ou há inconsistência na reserva ou no pagamento."
            ),
        },
    },
)
def cancelar_pedido(
    unidade_id: int,
    pedido_id: int,
    db: Session = Depends(get_db),
    usuario_autorizado: Usuario = Depends(
        exigir_perfil("GERENTE", "ATENDENTE")
    ),
):
    try:
        return cancelar_pedido_use_case(
            db=db,
            unidade_id=unidade_id,
            pedido_id=pedido_id,
            usuario_id=usuario_autorizado.id,
        )
    except PedidoCancelamentoNaoEncontrado as erro:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(erro),
        ) from erro
    except ErroCancelamentoPedido as erro:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(erro),
        ) from erro
