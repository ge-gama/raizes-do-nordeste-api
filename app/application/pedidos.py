from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.models import (
    EstoqueProdutoUnidade,
    ItemPedido,
    Pedido,
    Produto,
    ProdutoUnidade,
    StatusPedido,
    Unidade,
    MovimentacaoEstoque,
    OrigemMovimentacaoEstoque,
    Pagamento,
    PagamentoMockFixture,
    ResultadoPagamentoMock,
    StatusPagamento,
    TipoMovimentacaoEstoque,
    RegistroAuditoria,
    CanalPedido,
)


class ErroCriacaoPedido(Exception):
    """Erro-base para problemas ao criar um pedido."""


class UnidadeIndisponivel(ErroCriacaoPedido):
    pass


class ProdutoNaoPertenceUnidade(ErroCriacaoPedido):
    pass


class ProdutoInativo(ErroCriacaoPedido):
    pass


class EstoqueNaoCadastrado(ErroCriacaoPedido):
    pass


class EstoqueInsuficiente(ErroCriacaoPedido):
    pass


class ErroProcessamentoPagamento(Exception):
    pass


class PedidoPagamentoNaoEncontrado(ErroProcessamentoPagamento):
    pass


class PedidoNaoAguardandoPagamento(ErroProcessamentoPagamento):
    pass


class PedidoSemItens(ErroProcessamentoPagamento):
    pass


class EstoquePagamentoNaoCadastrado(ErroProcessamentoPagamento):
    pass


class EstoquePagamentoInsuficiente(ErroProcessamentoPagamento):
    pass


class ErroInicioPreparo(Exception):
    pass


class PedidoPreparoNaoEncontrado(ErroInicioPreparo):
    pass


class PedidoNaoConfirmado(ErroInicioPreparo):
    pass


class PagamentoNaoAprovado(ErroInicioPreparo):
    pass


class PedidoPreparoSemItens(ErroInicioPreparo):
    pass


class ReservaEstoqueInsuficiente(ErroInicioPreparo):
    pass


class ErroCancelamentoPedido(Exception):
    pass


class PedidoCancelamentoNaoEncontrado(ErroCancelamentoPedido):
    pass


class PedidoNaoCancelavel(ErroCancelamentoPedido):
    pass


class PagamentoAprovadoInconsistente(ErroCancelamentoPedido):
    pass


class ReservasDoPedidoInconsistentes(ErroCancelamentoPedido):
    pass


class ReservaNaoPodeSerLiberada(ErroCancelamentoPedido):
    pass


class CanalPedidoInvalido(ErroCriacaoPedido):
    pass



def criar_pedido(
    db: Session,
    unidade_id: int,
    itens: list[tuple[int, int]],
    canal_pedido: str,
) -> dict:
    try:
        canal_validado = CanalPedido(canal_pedido)
    except (ValueError, TypeError) as erro:
        raise CanalPedidoInvalido(
            "Canal de pedido inválido."
        ) from erro

    unidade = db.get(Unidade, unidade_id)

    if unidade is None or unidade.status != "ATIVA":
        raise UnidadeIndisponivel("Unidade nao encontrada ou inativa.")

    itens_validados = []
    quantidades_por_produto = {}
    total = Decimal("0.00")

    for produto_unidade_id, quantidade in itens:
        resultado = db.execute(
            select(ProdutoUnidade, Produto)
            .join(Produto, Produto.id == ProdutoUnidade.produto_id)
            .where(
                ProdutoUnidade.id == produto_unidade_id,
                ProdutoUnidade.unidade_id == unidade_id,
            )
        ).first()

        if resultado is None:
            raise ProdutoNaoPertenceUnidade(
                f"O produto vinculado {produto_unidade_id} "
                "nao pertence a esta unidade."
            )

        produto_unidade, produto = resultado

        if produto_unidade.status != "ATIVO" or not produto.ativo:
            raise ProdutoInativo(
                f"O produto {produto.nome} nao esta ativo."
            )

        quantidades_por_produto[produto_unidade_id] = (
            quantidades_por_produto.get(produto_unidade_id, 0)
            + quantidade
        )
        total += produto_unidade.preco * quantidade

        itens_validados.append(
            {
                "produto_unidade": produto_unidade,
                "produto": produto,
                "quantidade": quantidade,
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
            raise EstoqueNaoCadastrado(
                f"Nao ha estoque cadastrado para o produto "
                f"{produto_unidade_id}."
            )

        disponivel = (
            estoque.quantidade_fisica - estoque.quantidade_reservada
        )

        if disponivel < quantidade_necessaria:
            raise EstoqueInsuficiente(
                f"Estoque insuficiente para o produto "
                f"{produto_unidade_id}."
            )

    pedido = Pedido(
        unidade_id=unidade_id,
        canal_pedido=canal_validado.value,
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

def processar_pagamento(db: Session, unidade_id: int, pedido_id: int) -> dict:
    pedido = db.get(Pedido, pedido_id)

    if pedido is None or pedido.unidade_id != unidade_id:
        raise PedidoPagamentoNaoEncontrado(
            "Pedido nao encontrado nesta unidade."
        )

    if pedido.status != StatusPedido.AGUARDANDO_PAGAMENTO:
        raise PedidoNaoAguardandoPagamento(
            "O pedido nao esta aguardando pagamento."
        )

    itens = db.scalars(
        select(ItemPedido).where(ItemPedido.pedido_id == pedido_id)
    ).all()

    if not itens:
        raise PedidoSemItens("O pedido nao possui itens.")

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
        produto_unidade_id = item.produto_unidade_id
        quantidades_por_produto[produto_unidade_id] = (
            quantidades_por_produto.get(produto_unidade_id, 0)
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
            raise EstoquePagamentoNaoCadastrado(
                f"Nao ha estoque cadastrado para o produto "
                f"{produto_unidade_id}."
            )

        disponivel = estoque.quantidade_fisica - estoque.quantidade_reservada
        if disponivel < quantidade_necessaria:
            raise EstoquePagamentoInsuficiente(
                f"Estoque insuficiente para o produto "
                f"{produto_unidade_id}."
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

def iniciar_preparo(db: Session, unidade_id: int, pedido_id: int) -> dict:
    pedido = db.get(Pedido, pedido_id)

    if pedido is None or pedido.unidade_id != unidade_id:
        raise PedidoPreparoNaoEncontrado(
            "Pedido nao encontrado nesta unidade."
        )

    if pedido.status != StatusPedido.CONFIRMADO:
        raise PedidoNaoConfirmado(
            "Somente pedidos confirmados podem iniciar o preparo."
        )

    pagamento_aprovado = db.scalar(
        select(Pagamento).where(
            Pagamento.pedido_id == pedido_id,
            Pagamento.status == StatusPagamento.APROVADO,
        )
    )
    if pagamento_aprovado is None:
        raise PagamentoNaoAprovado(
            "O pedido nao possui pagamento aprovado."
        )

    itens = db.scalars(
        select(ItemPedido).where(ItemPedido.pedido_id == pedido_id)
    ).all()
    if not itens:
        raise PedidoPreparoSemItens("O pedido nao possui itens.")

    quantidades_por_produto = {}
    for item in itens:
        produto_unidade_id = item.produto_unidade_id
        quantidades_por_produto[produto_unidade_id] = (
            quantidades_por_produto.get(produto_unidade_id, 0)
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
            raise ReservaEstoqueInsuficiente(
                f"A reserva de estoque do produto "
                f"{produto_unidade_id} esta insuficiente."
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

def cancelar_pedido(
    db: Session,
    unidade_id: int,
    pedido_id: int,
    usuario_id: int,
) -> dict:
    pedido = db.get(Pedido, pedido_id)

    if pedido is None or pedido.unidade_id != unidade_id:
        raise PedidoCancelamentoNaoEncontrado(
            "Pedido nao encontrado nesta unidade."
        )

    estados_cancelaveis = {
        StatusPedido.AGUARDANDO_PAGAMENTO,
        StatusPedido.CONFIRMADO,
    }

    if pedido.status not in estados_cancelaveis:
        raise PedidoNaoCancelavel(
            "Somente pedidos aguardando pagamento ou confirmados "
            "podem ser cancelados antes do preparo."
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
        raise PagamentoAprovadoInconsistente(
            "O pedido confirmado precisa ter exatamente um pagamento "
            "aprovado para realizar o estorno simulado."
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
            raise ReservasDoPedidoInconsistentes(
                "A reserva de estoque do pedido nao corresponde aos itens; "
                "o cancelamento foi interrompido."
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
            raise ReservaNaoPodeSerLiberada(
                f"A reserva de estoque do produto {produto_id} "
                "nao pode ser liberada."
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
                usuario_id=usuario_id,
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
        "mensagem": "Pedido cancelado. O estorno, se aplicável, é simulado.",
    }