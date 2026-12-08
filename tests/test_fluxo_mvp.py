from fastapi.testclient import TestClient
from sqlalchemy import select

from app.infrastructure.database import SessionLocal
from app.infrastructure.models import (
    EstoqueProdutoUnidade,
    ItemPedido,
    MovimentacaoEstoque,
    Pagamento,
    Pedido,
    Produto,
    ProdutoUnidade,
    StatusPagamento,
    StatusPedido,
    TipoMovimentacaoEstoque,
    Unidade,
    Usuario,
)
from app.main import app


EMAIL_GERENTE = "mvp.gerente@example.com"
SENHA_GERENTE = "SenhaMvp123!"
CIDADE_UNIDADE = "Natividade"
UF_UNIDADE = "RJ"
NOME_PRODUTO = "Cuscuz MVP"
CHAVE_JWT_TESTE = "chave-local-exclusiva-para-testes-do-mvp"


def exibir_estado_banco(etapa, pedido_id, produto_unidade_id):
    print(f"\n--- Estado do banco: {etapa} ---")

    with SessionLocal() as db:
        pedido = db.get(Pedido, pedido_id)
        estoque = db.scalar(
            select(EstoqueProdutoUnidade).where(
                EstoqueProdutoUnidade.produto_unidade_id
                == produto_unidade_id
            )
        )
        itens = db.scalars(
            select(ItemPedido).where(ItemPedido.pedido_id == pedido_id)
        ).all()
        pagamentos = db.scalars(
            select(Pagamento).where(Pagamento.pedido_id == pedido_id)
        ).all()
        movimentacoes = db.scalars(
            select(MovimentacaoEstoque).where(
                MovimentacaoEstoque.pedido_id == pedido_id
            )
        ).all()

        print(
            f"Pedido: ID={pedido.id}, "
            f"canal={pedido.canal_pedido}, "
            f"status={pedido.status.value}, "
            f"total={pedido.total}"
        )

        print(f"Itens: {len(itens)}")
        for item in itens:
            print(
                f"  produto_unidade_id={item.produto_unidade_id}, "
                f"quantidade={item.quantidade}, "
                f"preco_unitario={item.preco_unitario}"
            )

        dados_pagamentos = [
            (pagamento.status.value, str(pagamento.valor))
            for pagamento in pagamentos
        ]
        print(f"Pagamentos: {dados_pagamentos}")

        print(
            f"Estoque: físico={estoque.quantidade_fisica}, "
            f"reservado={estoque.quantidade_reservada}"
        )

        dados_movimentacoes = [
            (movimento.tipo.value, movimento.quantidade)
            for movimento in movimentacoes
        ]
        print(f"Movimentações: {dados_movimentacoes}")


def test_fluxo_mvp_pedido_pagamento_e_inicio_do_preparo(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", CHAVE_JWT_TESTE)

    with SessionLocal() as db:
        unidade = db.scalar(
            select(Unidade).where(
                Unidade.cidade == CIDADE_UNIDADE,
                Unidade.uf == UF_UNIDADE,
            )
        )
        assert unidade is not None, (
            "Unidade de demonstração ausente. "
            "Execute o script de preparação do banco."
        )

        gerente = db.scalar(
            select(Usuario).where(Usuario.email == EMAIL_GERENTE)
        )
        assert gerente is not None, (
            "Gerente de demonstração ausente. "
            "Execute o script de preparação do banco."
        )

        produto = db.scalar(
            select(Produto).where(Produto.nome == NOME_PRODUTO)
        )
        assert produto is not None, (
            "Produto de demonstração ausente. "
            "Execute o script de preparação do banco."
        )

        produto_unidade = db.scalar(
            select(ProdutoUnidade).where(
                ProdutoUnidade.produto_id == produto.id,
                ProdutoUnidade.unidade_id == unidade.id,
            )
        )
        assert produto_unidade is not None

        estoque = db.scalar(
            select(EstoqueProdutoUnidade).where(
                EstoqueProdutoUnidade.produto_unidade_id
                == produto_unidade.id
            )
        )
        assert estoque is not None
        assert estoque.quantidade_fisica == 5, (
            "O teste espera o banco preparado com 5 unidades físicas."
        )
        assert estoque.quantidade_reservada == 0, (
            "O teste espera estoque sem reserva anterior."
        )

        unidade_id = unidade.id
        produto_unidade_id = produto_unidade.id

    with TestClient(app) as client:
        resposta_login = client.post(
            "/api/auth/login",
            json={
                "email": EMAIL_GERENTE,
                "senha": SENHA_GERENTE,
            },
        )

        assert resposta_login.status_code == 200
        token = resposta_login.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        resposta_pedido = client.post(
            f"/api/unidades/{unidade_id}/pedidos",
            headers=headers,
            json={
                "canalPedido": "BALCAO",
                "itens": [
                    {
                        "produto_unidade_id": produto_unidade_id,
                        "quantidade": 2,
                    }
                ],
            },
        )

        assert resposta_pedido.status_code == 201
        dados_pedido = resposta_pedido.json()
        pedido_id = dados_pedido["pedido_id"]

        assert dados_pedido["canal_pedido"] == "BALCAO"
        assert dados_pedido["status"] == "AGUARDANDO_PAGAMENTO"
        assert dados_pedido["total"] == 20.0

        exibir_estado_banco(
            "pedido criado",
            pedido_id,
            produto_unidade_id,
        )

        with SessionLocal() as db:
            pedido = db.get(Pedido, pedido_id)
            assert pedido is not None
            assert pedido.status == StatusPedido.AGUARDANDO_PAGAMENTO
            assert pedido.canal_pedido == "BALCAO"

            itens = db.scalars(
                select(ItemPedido).where(
                    ItemPedido.pedido_id == pedido_id
                )
            ).all()
            assert len(itens) == 1
            assert itens[0].quantidade == 2

        resposta_pagamento = client.post(
            f"/api/unidades/{unidade_id}/pedidos/{pedido_id}/pagamentos",
            headers=headers,
        )

        assert resposta_pagamento.status_code == 201
        dados_pagamento = resposta_pagamento.json()
        assert dados_pagamento["status_pagamento"] == "APROVADO"
        assert dados_pagamento["status_pedido"] == "CONFIRMADO"

        exibir_estado_banco(
            "pagamento aprovado",
            pedido_id,
            produto_unidade_id,
        )

        with SessionLocal() as db:
            pedido = db.get(Pedido, pedido_id)
            pagamento = db.scalar(
                select(Pagamento).where(
                    Pagamento.pedido_id == pedido_id
                )
            )
            estoque = db.scalar(
                select(EstoqueProdutoUnidade).where(
                    EstoqueProdutoUnidade.produto_unidade_id
                    == produto_unidade_id
                )
            )

            assert pedido is not None
            assert pedido.status == StatusPedido.CONFIRMADO
            assert pagamento is not None
            assert pagamento.status == StatusPagamento.APROVADO
            assert estoque is not None
            assert estoque.quantidade_fisica == 5
            assert estoque.quantidade_reservada == 2

        resposta_preparo = client.post(
            f"/api/unidades/{unidade_id}/pedidos/{pedido_id}/preparar",
            headers=headers,
        )

        assert resposta_preparo.status_code == 200
        assert resposta_preparo.json()["status"] == "EM_PREPARO"

        exibir_estado_banco(
            "preparo iniciado",
            pedido_id,
            produto_unidade_id,
        )

    with SessionLocal() as db:
        pedido = db.get(Pedido, pedido_id)
        estoque = db.scalar(
            select(EstoqueProdutoUnidade).where(
                EstoqueProdutoUnidade.produto_unidade_id
                == produto_unidade_id
            )
        )
        movimentacoes = db.scalars(
            select(MovimentacaoEstoque).where(
                MovimentacaoEstoque.pedido_id == pedido_id
            )
        ).all()

        assert pedido is not None
        assert pedido.status == StatusPedido.EM_PREPARO
        assert estoque is not None
        assert estoque.quantidade_fisica == 3
        assert estoque.quantidade_reservada == 0

        tipos_movimentacao = {
            movimento.tipo for movimento in movimentacoes
        }
        assert TipoMovimentacaoEstoque.RESERVA in tipos_movimentacao
        assert TipoMovimentacaoEstoque.BAIXA_DEFINITIVA in tipos_movimentacao