from decimal import Decimal

import jwt
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.database import get_db
from app.infrastructure.models import (
    EstoqueProdutoUnidade,
    FuncionarioUnidade,
    ItemPedido,
    MovimentacaoEstoque,
    OrigemMovimentacaoEstoque,
    Pagamento,
    PagamentoMockFixture,
    Pedido,
    Produto,
    ProdutoUnidade,
    RegistroAuditoria,
    ResultadoPagamentoMock,
    StatusPagamento,
    StatusPedido,
    TipoMovimentacaoEstoque,
    Unidade,
    Usuario,
)
from app.infrastructure.security import (
    create_access_token,
    decode_access_token,
    verify_password,
)

app = FastAPI(title="Raízes do Nordeste API")
bearer_scheme = HTTPBearer(auto_error=False)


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


class CancelamentoResponse(BaseModel):
    pedido_id: int
    status_pedido: str
    status_pagamento: str | None
    mensagem: str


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


@app.post(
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
    unidade = db.get(Unidade, unidade_id)

    if unidade is None or unidade.status != "ATIVA":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Unidade nao encontrada ou inativa.",
        )

    itens_validados = []
    quantidades_por_produto = {}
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

        quantidades_por_produto[item.produto_unidade_id] = (
            quantidades_por_produto.get(item.produto_unidade_id, 0)
            + item.quantidade
        )

        total += produto_unidade.preco * item.quantidade

        itens_validados.append(
            {
                "produto_unidade": produto_unidade,
                "produto": produto,
                "quantidade": item.quantidade,
            }
        )

    for produto_unidade_id, quantidade_necessaria in (
        quantidades_por_produto.items()
    ):
        estoque = db.scalar(
            select(EstoqueProdutoUnidade).where(
                EstoqueProdutoUnidade.produto_unidade_id
                == produto_unidade_id
            )
        )

        if estoque is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Nao ha estoque cadastrado para o produto "
                    f"{produto_unidade_id}."
                ),
            )

        disponivel = (
            estoque.quantidade_fisica - estoque.quantidade_reservada
        )

        if disponivel < quantidade_necessaria:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Estoque insuficiente para o produto "
                    f"{produto_unidade_id}."
                ),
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


@app.post(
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
    pedido = db.get(Pedido, pedido_id)

    if pedido is None or pedido.unidade_id != unidade_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pedido nao encontrado nesta unidade.",
        )

    if pedido.status != StatusPedido.AGUARDANDO_PAGAMENTO:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="O pedido nao esta aguardando pagamento.",
        )

    itens = db.scalars(
        select(ItemPedido).where(ItemPedido.pedido_id == pedido_id)
    ).all()

    if not itens:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="O pedido nao possui itens.",
        )

    pagamentos_existentes = db.scalars(
        select(Pagamento).where(Pagamento.pedido_id == pedido_id)
    ).all()

    tentativa_numero = len(pagamentos_existentes) + 1

    fixture = db.scalar(
        select(PagamentoMockFixture).where(
            PagamentoMockFixture.pedido_id == pedido_id,
            PagamentoMockFixture.tentativa_numero == tentativa_numero,
        )
    )

    quantidades_por_produto = {}

    for item in itens:
        quantidades_por_produto[item.produto_unidade_id] = (
            quantidades_por_produto.get(item.produto_unidade_id, 0)
            + item.quantidade
        )

    estoques = {}

    for produto_unidade_id, quantidade_necessaria in (
        quantidades_por_produto.items()
    ):
        estoque = db.scalar(
            select(EstoqueProdutoUnidade).where(
                EstoqueProdutoUnidade.produto_unidade_id
                == produto_unidade_id
            )
        )

        if estoque is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Nao ha estoque cadastrado para o produto "
                    f"{produto_unidade_id}."
                ),
            )

        disponivel = estoque.quantidade_fisica - estoque.quantidade_reservada

        if disponivel < quantidade_necessaria:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Estoque insuficiente para o produto "
                    f"{produto_unidade_id}."
                ),
            )

        estoques[produto_unidade_id] = estoque

    try:
        for item in itens:
            estoque = estoques[item.produto_unidade_id]
            estoque.quantidade_reservada += item.quantidade

            db.add(
                MovimentacaoEstoque(
                    produto_unidade_id=item.produto_unidade_id,
                    tipo=TipoMovimentacaoEstoque.RESERVA,
                    origem=OrigemMovimentacaoEstoque.AUTOMATICA,
                    quantidade=item.quantidade,
                    pedido_id=pedido_id,
                    item_pedido_id=item.id,
                )
            )

        resultado = (
            fixture.resultado
            if fixture is not None
            else ResultadoPagamentoMock.APROVADO
        )

        status_pagamento = StatusPagamento(resultado.value)

        pagamento = Pagamento(
            pedido_id=pedido_id,
            status=status_pagamento,
            valor=pedido.total,
            referencia_externa=(
                f"MOCK-PEDIDO-{pedido_id}-TENTATIVA-{tentativa_numero}"
            ),
        )

        db.add(pagamento)

        if status_pagamento == StatusPagamento.APROVADO:
            pedido.status = StatusPedido.CONFIRMADO
        else:
            for item in itens:
                estoque = estoques[item.produto_unidade_id]
                estoque.quantidade_reservada -= item.quantidade

                db.add(
                    MovimentacaoEstoque(
                        produto_unidade_id=item.produto_unidade_id,
                        tipo=TipoMovimentacaoEstoque.LIBERACAO_RESERVA,
                        origem=OrigemMovimentacaoEstoque.AUTOMATICA,
                        quantidade=item.quantidade,
                        pedido_id=pedido_id,
                        item_pedido_id=item.id,
                    )
                )

        db.commit()
        db.refresh(pagamento)
        db.refresh(pedido)

    except Exception:
        db.rollback()
        raise

    return {
        "pedido_id": pedido_id,
        "tentativa_numero": tentativa_numero,
        "pagamento_id": pagamento.id,
        "status_pagamento": pagamento.status.value,
        "status_pedido": pedido.status.value,
        "valor": pagamento.valor,
        "referencia_externa": pagamento.referencia_externa,
    }


@app.post(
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
    pedido = db.get(Pedido, pedido_id)

    if pedido is None or pedido.unidade_id != unidade_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pedido nao encontrado nesta unidade.",
        )

    if pedido.status != StatusPedido.CONFIRMADO:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Somente pedidos confirmados podem iniciar o preparo.",
        )

    pagamento_aprovado = db.scalar(
        select(Pagamento).where(
            Pagamento.pedido_id == pedido_id,
            Pagamento.status == StatusPagamento.APROVADO,
        )
    )

    if pagamento_aprovado is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="O pedido nao possui pagamento aprovado.",
        )

    itens = db.scalars(
        select(ItemPedido).where(ItemPedido.pedido_id == pedido_id)
    ).all()

    if not itens:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="O pedido nao possui itens.",
        )

    quantidades_por_produto = {}

    for item in itens:
        quantidades_por_produto[item.produto_unidade_id] = (
            quantidades_por_produto.get(item.produto_unidade_id, 0)
            + item.quantidade
        )

    estoques = {}

    for produto_unidade_id, quantidade_necessaria in (
        quantidades_por_produto.items()
    ):
        estoque = db.scalar(
            select(EstoqueProdutoUnidade).where(
                EstoqueProdutoUnidade.produto_unidade_id
                == produto_unidade_id
            )
        )

        if (
            estoque is None
            or estoque.quantidade_reservada < quantidade_necessaria
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"A reserva de estoque do produto "
                    f"{produto_unidade_id} esta insuficiente."
                ),
            )

        estoques[produto_unidade_id] = estoque

    try:
        for item in itens:
            estoque = estoques[item.produto_unidade_id]
            estoque.quantidade_fisica -= item.quantidade
            estoque.quantidade_reservada -= item.quantidade

            db.add(
                MovimentacaoEstoque(
                    produto_unidade_id=item.produto_unidade_id,
                    tipo=TipoMovimentacaoEstoque.BAIXA_DEFINITIVA,
                    origem=OrigemMovimentacaoEstoque.AUTOMATICA,
                    quantidade=item.quantidade,
                    pedido_id=pedido_id,
                    item_pedido_id=item.id,
                )
            )

        pedido.status = StatusPedido.EM_PREPARO

        db.commit()
        db.refresh(pedido)

    except Exception:
        db.rollback()
        raise

    return {
        "pedido_id": pedido.id,
        "status": pedido.status.value,
        "mensagem": "Pedido encaminhado para preparo.",
    }


@app.post(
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


@app.post(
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


@app.post(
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
    pedido = db.get(Pedido, pedido_id)

    if pedido is None or pedido.unidade_id != unidade_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pedido nao encontrado nesta unidade.",
        )

    estados_cancelaveis = {
        StatusPedido.AGUARDANDO_PAGAMENTO,
        StatusPedido.CONFIRMADO,
    }

    if pedido.status not in estados_cancelaveis:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Somente pedidos aguardando pagamento ou confirmados "
                "podem ser cancelados antes do preparo."
            ),
        )

    pagamentos_aprovados = db.scalars(
        select(Pagamento).where(
            Pagamento.pedido_id == pedido_id,
            Pagamento.status == StatusPagamento.APROVADO,
        )
    ).all()

    if (
        pedido.status == StatusPedido.CONFIRMADO
        and len(pagamentos_aprovados) != 1
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "O pedido confirmado precisa ter exatamente um pagamento "
                "aprovado para realizar o estorno simulado."
            ),
        )

    movimentos = db.scalars(
        select(MovimentacaoEstoque).where(
            MovimentacaoEstoque.pedido_id == pedido_id
        )
    ).all()

    reserva_pendente_por_produto = {}

    for movimento in movimentos:
        produto_id = movimento.produto_unidade_id

        if movimento.tipo == TipoMovimentacaoEstoque.RESERVA:
            reserva_pendente_por_produto[produto_id] = (
                reserva_pendente_por_produto.get(produto_id, 0)
                + movimento.quantidade
            )

        elif movimento.tipo in {
            TipoMovimentacaoEstoque.LIBERACAO_RESERVA,
            TipoMovimentacaoEstoque.BAIXA_DEFINITIVA,
        }:
            reserva_pendente_por_produto[produto_id] = (
                reserva_pendente_por_produto.get(produto_id, 0)
                - movimento.quantidade
            )

    reservas_a_liberar = {
        produto_id: quantidade
        for produto_id, quantidade in reserva_pendente_por_produto.items()
        if quantidade > 0
    }

    if pedido.status == StatusPedido.CONFIRMADO:
        itens = db.scalars(
            select(ItemPedido).where(ItemPedido.pedido_id == pedido_id)
        ).all()

        quantidades_do_pedido = {}

        for item in itens:
            quantidades_do_pedido[item.produto_unidade_id] = (
                quantidades_do_pedido.get(item.produto_unidade_id, 0)
                + item.quantidade
            )

        if reservas_a_liberar != quantidades_do_pedido:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "A reserva de estoque do pedido nao corresponde aos itens; "
                    "o cancelamento foi interrompido."
                ),
            )

    estoques = {}

    for produto_id, quantidade_a_liberar in reservas_a_liberar.items():
        estoque = db.scalar(
            select(EstoqueProdutoUnidade).where(
                EstoqueProdutoUnidade.produto_unidade_id == produto_id
            )
        )

        if (
            estoque is None
            or estoque.quantidade_reservada < quantidade_a_liberar
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"A reserva de estoque do produto {produto_id} "
                    "nao pode ser liberada."
                ),
            )

        estoques[produto_id] = estoque

    try:
        for produto_id, quantidade_a_liberar in reservas_a_liberar.items():
            estoque = estoques[produto_id]
            estoque.quantidade_reservada -= quantidade_a_liberar

            db.add(
                MovimentacaoEstoque(
                    produto_unidade_id=produto_id,
                    tipo=TipoMovimentacaoEstoque.LIBERACAO_RESERVA,
                    origem=OrigemMovimentacaoEstoque.AUTOMATICA,
                    quantidade=quantidade_a_liberar,
                    pedido_id=pedido_id,
                )
            )

        if pagamentos_aprovados:
            pagamentos_aprovados[0].status = StatusPagamento.ESTORNADO
            detalhe_auditoria = (
                "Pedido cancelado antes do preparo; "
                "estorno simulado do pagamento aprovado."
            )
        else:
            detalhe_auditoria = (
                "Pedido cancelado antes do pagamento; "
                "nenhum estorno foi necessário."
            )

        pedido.status = StatusPedido.CANCELADO

        db.add(
            RegistroAuditoria(
                usuario_id=usuario_autorizado.id,
                unidade_id=unidade_id,
                acao="CANCELAMENTO_PEDIDO",
                entidade="Pedido",
                entidade_id=str(pedido_id),
                detalhes=detalhe_auditoria,
            )
        )

        db.commit()
        db.refresh(pedido)

        if pagamentos_aprovados:
            db.refresh(pagamentos_aprovados[0])

    except Exception:
        db.rollback()
        raise

    return {
        "pedido_id": pedido.id,
        "status_pedido": pedido.status.value,
        "status_pagamento": (
            pagamentos_aprovados[0].status.value
            if pagamentos_aprovados
            else None
        ),
        "mensagem": "Pedido cancelado. O estorno, se aplicável, e simulado.",
    }
