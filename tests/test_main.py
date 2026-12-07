from fastapi.testclient import TestClient

from decimal import Decimal

from app.infrastructure.models import FuncionarioUnidade, Unidade, Usuario, EstoqueProdutoUnidade, Produto, \
    ProdutoUnidade, ResultadoPagamentoMock, PagamentoMockFixture, Pedido, StatusPedido, RegistroAuditoria, \
    Pagamento, StatusPagamento
from app.infrastructure.security import create_access_token, decode_access_token, hash_password

from app.main import app


client = TestClient(app)


def test_rota_inicial_responde_com_sucesso():
    response = client.get("/")

    assert response.status_code == 200
    assert "mensagem" in response.json()

def test_consultar_usuario_sem_token_retorna_401():
    response = client.get("/api/auth/me")

    assert response.status_code == 401

def test_consultar_usuario_com_token_invalido_retorna_401(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "chave-temporaria-de-testes-com-mais-de-32-bytes")

    response = client.get(
        "/api/auth/me",
        headers={"Authorization": "Bearer token-invalido"},
    )

    assert response.status_code == 401

def test_token_criado_pode_ser_validado(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "chave-temporaria-de-testes-com-mais-de-32-bytes")

    token = create_access_token(subject="123")
    payload = decode_access_token(token)

    assert payload["sub"] == "123"

def test_login_com_usuario_inexistente_retorna_401():
    response = client.post(
        "/api/auth/login",
        json={"email": "inexistente@example.com", "senha": "senha-incorreta"},
    )

    assert response.status_code == 401

def test_login_sem_senha_retorna_422():
    response = client.post(
        "/api/auth/login",
        json={"email": "teste@example.com"},
    )

    assert response.status_code == 422

def test_login_sem_email_retorna_422():
    response = client.post(
        "/api/auth/login",
        json={"senha": "senha-incorreta"},
    )

    assert response.status_code == 422

def test_token_valido_de_usuario_inexistente_retorna_401(monkeypatch):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "chave-temporaria-de-testes-com-mais-de-32-bytes",
    )
    token = create_access_token(subject="999999")

    response = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401

def test_login_com_credenciais_validas_retorna_token(
    banco_de_teste,
    monkeypatch,
):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "chave-temporaria-de-testes-com-mais-de-32-bytes",
    )

    usuario = Usuario(
        nome="Usuário de Teste",
        email="teste@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=True,
    )
    banco_de_teste.add(usuario)
    banco_de_teste.commit()

    response = client.post(
        "/api/auth/login",
        json={"email": "teste@example.com", "senha": "senha-de-teste"},
    )

    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    assert response.json()["access_token"]

def test_login_com_usuario_inativo_retorna_401(banco_de_teste):
    usuario = Usuario(
        nome="Usuário Inativo",
        email="inativo@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=False,
    )
    banco_de_teste.add(usuario)
    banco_de_teste.commit()

    response = client.post(
        "/api/auth/login",
        json={"email": "inativo@example.com", "senha": "senha-de-teste"},
    )

    assert response.status_code == 401

def test_consultar_usuario_atual_com_token_valido_retorna_dados(
    banco_de_teste,
    monkeypatch,
):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "chave-temporaria-de-testes-com-mais-de-32-bytes",
    )

    usuario = Usuario(
        nome="Usuário de Teste",
        email="teste@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=True,
    )
    banco_de_teste.add(usuario)
    banco_de_teste.commit()
    banco_de_teste.refresh(usuario)

    token = create_access_token(subject=str(usuario.id))
    response = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "id": usuario.id,
        "nome": "Usuário de Teste",
        "email": "teste@example.com",
    }

def test_consultar_usuario_inativo_com_token_retorna_401(
    banco_de_teste,
    monkeypatch,
):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "chave-temporaria-de-testes-com-mais-de-32-bytes",
    )

    usuario = Usuario(
        nome="Usuário Inativo",
        email="inativo@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=False,
    )
    banco_de_teste.add(usuario)
    banco_de_teste.commit()
    banco_de_teste.refresh(usuario)

    token = create_access_token(subject=str(usuario.id))
    response = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401

def test_atendente_nao_pode_listar_funcionarios(
    banco_de_teste,
    monkeypatch,
):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "chave-temporaria-de-testes-com-mais-de-32-bytes",
    )

    usuario = Usuario(
        nome="Atendente de Teste",
        email="atendente@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=True,
    )
    unidade = Unidade(cidade="Natividade", uf="RJ")

    banco_de_teste.add_all([usuario, unidade])
    banco_de_teste.flush()

    vinculo = FuncionarioUnidade(
        usuario_id=usuario.id,
        unidade_id=unidade.id,
        perfil="ATENDENTE",
    )
    banco_de_teste.add(vinculo)
    banco_de_teste.commit()

    token = create_access_token(subject=str(usuario.id))
    response = client.get(
        f"/api/unidades/{unidade.id}/funcionarios",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403

def test_gerente_pode_listar_funcionarios(
    banco_de_teste,
    monkeypatch,
):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "chave-temporaria-de-testes-com-mais-de-32-bytes",
    )

    gerente = Usuario(
        nome="Gerente de Teste",
        email="gerente@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=True,
    )
    atendente = Usuario(
        nome="Atendente de Teste",
        email="atendente@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=True,
    )
    unidade = Unidade(cidade="Natividade", uf="RJ")

    banco_de_teste.add_all([gerente, atendente, unidade])
    banco_de_teste.flush()

    banco_de_teste.add_all([
        FuncionarioUnidade(
            usuario_id=gerente.id,
            unidade_id=unidade.id,
            perfil="GERENTE",
        ),
        FuncionarioUnidade(
            usuario_id=atendente.id,
            unidade_id=unidade.id,
            perfil="ATENDENTE",
        ),
    ])
    banco_de_teste.commit()

    token = create_access_token(subject=str(gerente.id))
    response = client.get(
        f"/api/unidades/{unidade.id}/funcionarios",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "unidade_id": unidade.id,
        "funcionarios": [
            {
                "usuario_id": atendente.id,
                "nome": "Atendente de Teste",
                "email": "atendente@example.com",
                "perfil": "ATENDENTE",
            },
            {
                "usuario_id": gerente.id,
                "nome": "Gerente de Teste",
                "email": "gerente@example.com",
                "perfil": "GERENTE",
            },
        ],
    }

def test_gerente_nao_pode_listar_funcionarios_de_outra_unidade(
    banco_de_teste,
    monkeypatch,
):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "chave-temporaria-de-testes-com-mais-de-32-bytes",
    )

    gerente = Usuario(
        nome="Gerente de Teste",
        email="gerente@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=True,
    )
    unidade_vinculada = Unidade(cidade="Natividade", uf="RJ")
    outra_unidade = Unidade(cidade="Macaé", uf="RJ")

    banco_de_teste.add_all([gerente, unidade_vinculada, outra_unidade])
    banco_de_teste.flush()

    banco_de_teste.add(
        FuncionarioUnidade(
            usuario_id=gerente.id,
            unidade_id=unidade_vinculada.id,
            perfil="GERENTE",
        )
    )
    banco_de_teste.commit()

    token = create_access_token(subject=str(gerente.id))
    response = client.get(
        f"/api/unidades/{outra_unidade.id}/funcionarios",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403

def test_usuario_sem_vinculo_nao_pode_listar_funcionarios(
    banco_de_teste,
    monkeypatch,
):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "chave-temporaria-de-testes-com-mais-de-32-bytes",
    )

    usuario = Usuario(
        nome="Usuário sem Vínculo",
        email="sem.vinculo@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=True,
    )
    unidade = Unidade(cidade="Natividade", uf="RJ")

    banco_de_teste.add_all([usuario, unidade])
    banco_de_teste.flush()

    token = create_access_token(subject=str(usuario.id))
    response = client.get(
        f"/api/unidades/{unidade.id}/funcionarios",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403

def test_criar_pedido_valido_calcula_total_e_nao_reserva_estoque(
    banco_de_teste,
    monkeypatch,
):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "chave-temporaria-de-testes-com-mais-de-32-bytes",
    )

    usuario = Usuario(
        nome="Atendente de Teste",
        email="atendente.pedido@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=True,
    )
    unidade = Unidade(cidade="Natividade", uf="RJ")
    produto = Produto(nome="Cuscuz", ativo=True)

    banco_de_teste.add_all([usuario, unidade, produto])
    banco_de_teste.flush()

    banco_de_teste.add(
        FuncionarioUnidade(
            usuario_id=usuario.id,
            unidade_id=unidade.id,
            perfil="ATENDENTE",
        )
    )

    produto_unidade = ProdutoUnidade(
        produto_id=produto.id,
        unidade_id=unidade.id,
        preco=Decimal("12.50"),
        status="ATIVO",
    )
    banco_de_teste.add(produto_unidade)
    banco_de_teste.flush()

    banco_de_teste.add(
        EstoqueProdutoUnidade(
            produto_unidade_id=produto_unidade.id,
            quantidade_fisica=5,
            quantidade_reservada=0,
        )
    )
    banco_de_teste.commit()

    token = create_access_token(subject=str(usuario.id))
    response = client.post(
        f"/api/unidades/{unidade.id}/pedidos",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "itens": [
                {
                    "produto_unidade_id": produto_unidade.id,
                    "quantidade": 2,
                }
            ]
        },
    )

    assert response.status_code == 201
    assert response.json()["unidade_id"] == unidade.id
    assert response.json()["canal_pedido"] == "BALCAO"
    assert response.json()["modalidade"] == "RETIRADA"
    assert response.json()["status"] == "AGUARDANDO_PAGAMENTO"
    assert response.json()["total"] == 25.0
    assert response.json()["itens"] == [
        {
            "produto_unidade_id": produto_unidade.id,
            "nome": "Cuscuz",
            "quantidade": 2,
            "preco_unitario": 12.5,
        }
    ]

def test_criar_pedido_com_produto_de_outra_unidade_retorna_422(
    banco_de_teste,
    monkeypatch,
):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "chave-temporaria-de-testes-com-mais-de-32-bytes",
    )

    usuario = Usuario(
        nome="Atendente de Teste",
        email="atendente.produto@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=True,
    )
    unidade_alvo = Unidade(cidade="Natividade", uf="RJ")
    outra_unidade = Unidade(cidade="Macaé", uf="RJ")
    produto = Produto(nome="Cuscuz", ativo=True)

    banco_de_teste.add_all([
        usuario,
        unidade_alvo,
        outra_unidade,
        produto,
    ])
    banco_de_teste.flush()

    banco_de_teste.add(
        FuncionarioUnidade(
            usuario_id=usuario.id,
            unidade_id=unidade_alvo.id,
            perfil="ATENDENTE",
        )
    )

    produto_de_outra_unidade = ProdutoUnidade(
        produto_id=produto.id,
        unidade_id=outra_unidade.id,
        preco=Decimal("12.50"),
        status="ATIVO",
    )
    banco_de_teste.add(produto_de_outra_unidade)
    banco_de_teste.commit()

    token = create_access_token(subject=str(usuario.id))
    response = client.post(
        f"/api/unidades/{unidade_alvo.id}/pedidos",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "itens": [
                {
                    "produto_unidade_id": produto_de_outra_unidade.id,
                    "quantidade": 1,
                }
            ]
        },
    )

    assert response.status_code == 422

def test_criar_pedido_com_estoque_insuficiente_retorna_409(
    banco_de_teste,
    monkeypatch,
):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "chave-temporaria-de-testes-com-mais-de-32-bytes",
    )

    usuario = Usuario(
        nome="Atendente de Teste",
        email="atendente.estoque@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=True,
    )
    unidade = Unidade(cidade="Natividade", uf="RJ")
    produto = Produto(nome="Cuscuz", ativo=True)

    banco_de_teste.add_all([usuario, unidade, produto])
    banco_de_teste.flush()

    banco_de_teste.add(
        FuncionarioUnidade(
            usuario_id=usuario.id,
            unidade_id=unidade.id,
            perfil="ATENDENTE",
        )
    )

    produto_unidade = ProdutoUnidade(
        produto_id=produto.id,
        unidade_id=unidade.id,
        preco=Decimal("12.50"),
        status="ATIVO",
    )
    banco_de_teste.add(produto_unidade)
    banco_de_teste.flush()

    banco_de_teste.add(
        EstoqueProdutoUnidade(
            produto_unidade_id=produto_unidade.id,
            quantidade_fisica=1,
            quantidade_reservada=0,
        )
    )
    banco_de_teste.commit()

    token = create_access_token(subject=str(usuario.id))
    response = client.post(
        f"/api/unidades/{unidade.id}/pedidos",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "itens": [
                {
                    "produto_unidade_id": produto_unidade.id,
                    "quantidade": 2,
                }
            ]
        },
    )

    assert response.status_code == 409

def test_criar_pedido_com_quantidade_zero_retorna_422(
    banco_de_teste,
    monkeypatch,
):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "chave-temporaria-de-testes-com-mais-de-32-bytes",
    )

    usuario = Usuario(
        nome="Atendente de Teste",
        email="atendente.quantidade@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=True,
    )
    unidade = Unidade(cidade="Natividade", uf="RJ")

    banco_de_teste.add_all([usuario, unidade])
    banco_de_teste.flush()
    banco_de_teste.add(
        FuncionarioUnidade(
            usuario_id=usuario.id,
            unidade_id=unidade.id,
            perfil="ATENDENTE",
        )
    )
    banco_de_teste.commit()

    token = create_access_token(subject=str(usuario.id))
    response = client.post(
        f"/api/unidades/{unidade.id}/pedidos",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "itens": [
                {
                    "produto_unidade_id": 1,
                    "quantidade": 0,
                }
            ]
        },
    )

    assert response.status_code == 422

def test_criar_pedido_com_produto_inativo_retorna_422(
    banco_de_teste,
    monkeypatch,
):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "chave-temporaria-de-testes-com-mais-de-32-bytes",
    )

    usuario = Usuario(
        nome="Atendente de Teste",
        email="atendente.produto.inativo@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=True,
    )
    unidade = Unidade(cidade="Natividade", uf="RJ")
    produto = Produto(nome="Cuscuz", ativo=False)

    banco_de_teste.add_all([usuario, unidade, produto])
    banco_de_teste.flush()

    banco_de_teste.add(
        FuncionarioUnidade(
            usuario_id=usuario.id,
            unidade_id=unidade.id,
            perfil="ATENDENTE",
        )
    )

    produto_unidade = ProdutoUnidade(
        produto_id=produto.id,
        unidade_id=unidade.id,
        preco=Decimal("12.50"),
        status="ATIVO",
    )
    banco_de_teste.add(produto_unidade)
    banco_de_teste.commit()

    token = create_access_token(subject=str(usuario.id))
    response = client.post(
        f"/api/unidades/{unidade.id}/pedidos",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "itens": [
                {
                    "produto_unidade_id": produto_unidade.id,
                    "quantidade": 1,
                }
            ]
        },
    )

    assert response.status_code == 422

def test_pagamento_aprovado_confirma_pedido_e_reserva_estoque(
    banco_de_teste,
    monkeypatch,
):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "chave-temporaria-de-testes-com-mais-de-32-bytes",
    )

    usuario = Usuario(
        nome="Atendente de Teste",
        email="atendente.pagamento@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=True,
    )
    unidade = Unidade(cidade="Natividade", uf="RJ")
    produto = Produto(nome="Cuscuz", ativo=True)

    banco_de_teste.add_all([usuario, unidade, produto])
    banco_de_teste.flush()

    banco_de_teste.add(
        FuncionarioUnidade(
            usuario_id=usuario.id,
            unidade_id=unidade.id,
            perfil="ATENDENTE",
        )
    )

    produto_unidade = ProdutoUnidade(
        produto_id=produto.id,
        unidade_id=unidade.id,
        preco=Decimal("12.50"),
        status="ATIVO",
    )
    banco_de_teste.add(produto_unidade)
    banco_de_teste.flush()

    estoque = EstoqueProdutoUnidade(
        produto_unidade_id=produto_unidade.id,
        quantidade_fisica=5,
        quantidade_reservada=0,
    )
    banco_de_teste.add(estoque)
    banco_de_teste.commit()

    token = create_access_token(subject=str(usuario.id))
    headers = {"Authorization": f"Bearer {token}"}

    resposta_pedido = client.post(
        f"/api/unidades/{unidade.id}/pedidos",
        headers=headers,
        json={
            "itens": [
                {
                    "produto_unidade_id": produto_unidade.id,
                    "quantidade": 2,
                }
            ]
        },
    )
    assert resposta_pedido.status_code == 201
    pedido_id = resposta_pedido.json()["pedido_id"]

    resposta_pagamento = client.post(
        f"/api/unidades/{unidade.id}/pedidos/{pedido_id}/pagamentos",
        headers=headers,
    )

    assert resposta_pagamento.status_code == 201
    assert resposta_pagamento.json()["status_pagamento"] == "APROVADO"
    assert resposta_pagamento.json()["status_pedido"] == "CONFIRMADO"
    assert resposta_pagamento.json()["valor"] == 25.0

    banco_de_teste.refresh(estoque)
    assert estoque.quantidade_fisica == 5
    assert estoque.quantidade_reservada == 2

def test_pagamento_recusado_libera_reserva(
    banco_de_teste,
    monkeypatch,
):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "chave-temporaria-de-testes-com-mais-de-32-bytes",
    )

    usuario = Usuario(
        nome="Atendente de Teste",
        email="atendente.recusa@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=True,
    )
    unidade = Unidade(cidade="Natividade", uf="RJ")
    produto = Produto(nome="Cuscuz", ativo=True)

    banco_de_teste.add_all([usuario, unidade, produto])
    banco_de_teste.flush()

    banco_de_teste.add(
        FuncionarioUnidade(
            usuario_id=usuario.id,
            unidade_id=unidade.id,
            perfil="ATENDENTE",
        )
    )

    produto_unidade = ProdutoUnidade(
        produto_id=produto.id,
        unidade_id=unidade.id,
        preco=Decimal("12.50"),
        status="ATIVO",
    )
    banco_de_teste.add(produto_unidade)
    banco_de_teste.flush()

    estoque = EstoqueProdutoUnidade(
        produto_unidade_id=produto_unidade.id,
        quantidade_fisica=5,
        quantidade_reservada=0,
    )
    banco_de_teste.add(estoque)
    banco_de_teste.commit()

    token = create_access_token(subject=str(usuario.id))
    headers = {"Authorization": f"Bearer {token}"}

    resposta_pedido = client.post(
        f"/api/unidades/{unidade.id}/pedidos",
        headers=headers,
        json={
            "itens": [
                {
                    "produto_unidade_id": produto_unidade.id,
                    "quantidade": 2,
                }
            ]
        },
    )
    assert resposta_pedido.status_code == 201
    pedido_id = resposta_pedido.json()["pedido_id"]

    banco_de_teste.add(
        PagamentoMockFixture(
            pedido_id=pedido_id,
            tentativa_numero=1,
            resultado=ResultadoPagamentoMock.RECUSADO,
        )
    )
    banco_de_teste.commit()

    resposta_pagamento = client.post(
        f"/api/unidades/{unidade.id}/pedidos/{pedido_id}/pagamentos",
        headers=headers,
    )

    assert resposta_pagamento.status_code == 201
    assert resposta_pagamento.json()["status_pagamento"] == "RECUSADO"
    assert resposta_pagamento.json()["status_pedido"] == "AGUARDANDO_PAGAMENTO"

    banco_de_teste.refresh(estoque)
    assert estoque.quantidade_fisica == 5
    assert estoque.quantidade_reservada == 0

def test_pagamento_com_falha_libera_reserva(
    banco_de_teste,
    monkeypatch,
):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "chave-temporaria-de-testes-com-mais-de-32-bytes",
    )

    usuario = Usuario(
        nome="Atendente de Teste",
        email="atendente.falha@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=True,
    )
    unidade = Unidade(cidade="Natividade", uf="RJ")
    produto = Produto(nome="Cuscuz", ativo=True)

    banco_de_teste.add_all([usuario, unidade, produto])
    banco_de_teste.flush()

    banco_de_teste.add(
        FuncionarioUnidade(
            usuario_id=usuario.id,
            unidade_id=unidade.id,
            perfil="ATENDENTE",
        )
    )

    produto_unidade = ProdutoUnidade(
        produto_id=produto.id,
        unidade_id=unidade.id,
        preco=Decimal("12.50"),
        status="ATIVO",
    )
    banco_de_teste.add(produto_unidade)
    banco_de_teste.flush()

    estoque = EstoqueProdutoUnidade(
        produto_unidade_id=produto_unidade.id,
        quantidade_fisica=5,
        quantidade_reservada=0,
    )
    banco_de_teste.add(estoque)
    banco_de_teste.commit()

    token = create_access_token(subject=str(usuario.id))
    headers = {"Authorization": f"Bearer {token}"}

    resposta_pedido = client.post(
        f"/api/unidades/{unidade.id}/pedidos",
        headers=headers,
        json={
            "itens": [
                {
                    "produto_unidade_id": produto_unidade.id,
                    "quantidade": 2,
                }
            ]
        },
    )
    assert resposta_pedido.status_code == 201
    pedido_id = resposta_pedido.json()["pedido_id"]

    banco_de_teste.add(
        PagamentoMockFixture(
            pedido_id=pedido_id,
            tentativa_numero=1,
            resultado=ResultadoPagamentoMock.FALHA,
        )
    )
    banco_de_teste.commit()

    resposta_pagamento = client.post(
        f"/api/unidades/{unidade.id}/pedidos/{pedido_id}/pagamentos",
        headers=headers,
    )

    assert resposta_pagamento.status_code == 201
    assert resposta_pagamento.json()["status_pagamento"] == "FALHA"
    assert resposta_pagamento.json()["status_pedido"] == "AGUARDANDO_PAGAMENTO"

    banco_de_teste.refresh(estoque)
    assert estoque.quantidade_fisica == 5
    assert estoque.quantidade_reservada == 0

def test_iniciar_preparo_baixa_estoque_e_limpa_reserva(
    banco_de_teste,
    monkeypatch,
):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "chave-temporaria-de-testes-com-mais-de-32-bytes",
    )

    usuario_atendente = Usuario(
        nome="Atendente de Teste",
        email="atendente.preparo@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=True,
    )
    usuario_cozinha = Usuario(
        nome="Cozinha de Teste",
        email="cozinha.preparo@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=True,
    )
    unidade = Unidade(cidade="Natividade", uf="RJ")
    produto = Produto(nome="Cuscuz", ativo=True)

    banco_de_teste.add_all([
        usuario_atendente,
        usuario_cozinha,
        unidade,
        produto,
    ])
    banco_de_teste.flush()

    banco_de_teste.add_all([
        FuncionarioUnidade(
            usuario_id=usuario_atendente.id,
            unidade_id=unidade.id,
            perfil="ATENDENTE",
        ),
        FuncionarioUnidade(
            usuario_id=usuario_cozinha.id,
            unidade_id=unidade.id,
            perfil="COZINHA",
        ),
    ])

    produto_unidade = ProdutoUnidade(
        produto_id=produto.id,
        unidade_id=unidade.id,
        preco=Decimal("12.50"),
        status="ATIVO",
    )
    banco_de_teste.add(produto_unidade)
    banco_de_teste.flush()

    estoque = EstoqueProdutoUnidade(
        produto_unidade_id=produto_unidade.id,
        quantidade_fisica=5,
        quantidade_reservada=0,
    )
    banco_de_teste.add(estoque)
    banco_de_teste.commit()

    token_atendente = create_access_token(
        subject=str(usuario_atendente.id)
    )
    headers_atendente = {
        "Authorization": f"Bearer {token_atendente}"
    }

    resposta_pedido = client.post(
        f"/api/unidades/{unidade.id}/pedidos",
        headers=headers_atendente,
        json={
            "itens": [
                {
                    "produto_unidade_id": produto_unidade.id,
                    "quantidade": 2,
                }
            ]
        },
    )
    assert resposta_pedido.status_code == 201
    pedido_id = resposta_pedido.json()["pedido_id"]

    resposta_pagamento = client.post(
        f"/api/unidades/{unidade.id}/pedidos/{pedido_id}/pagamentos",
        headers=headers_atendente,
    )
    assert resposta_pagamento.status_code == 201

    token_cozinha = create_access_token(
        subject=str(usuario_cozinha.id)
    )
    headers_cozinha = {
        "Authorization": f"Bearer {token_cozinha}"
    }

    resposta_preparo = client.post(
        f"/api/unidades/{unidade.id}/pedidos/{pedido_id}/preparar",
        headers=headers_cozinha,
    )

    assert resposta_preparo.status_code == 200
    assert resposta_preparo.json()["status"] == "EM_PREPARO"

    banco_de_teste.refresh(estoque)
    assert estoque.quantidade_fisica == 3
    assert estoque.quantidade_reservada == 0

def test_marcar_pedido_em_preparo_como_pronto(
    banco_de_teste,
    monkeypatch,
):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "chave-temporaria-de-testes-com-mais-de-32-bytes",
    )

    usuario_cozinha = Usuario(
        nome="Cozinha de Teste",
        email="cozinha.pronto@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=True,
    )
    unidade = Unidade(cidade="Natividade", uf="RJ")

    banco_de_teste.add_all([usuario_cozinha, unidade])
    banco_de_teste.flush()

    banco_de_teste.add(
        FuncionarioUnidade(
            usuario_id=usuario_cozinha.id,
            unidade_id=unidade.id,
            perfil="COZINHA",
        )
    )

    pedido = Pedido(
        unidade_id=unidade.id,
        canal_pedido="BALCAO",
        modalidade="RETIRADA",
        status=StatusPedido.EM_PREPARO,
        total=Decimal("12.50"),
    )
    banco_de_teste.add(pedido)
    banco_de_teste.commit()

    token = create_access_token(subject=str(usuario_cozinha.id))
    response = client.post(
        f"/api/unidades/{unidade.id}/pedidos/{pedido.id}/pronto",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["pedido_id"] == pedido.id
    assert response.json()["status"] == "PRONTO"

    banco_de_teste.refresh(pedido)
    assert pedido.status == StatusPedido.PRONTO

def test_finalizar_pedido_pronto(
    banco_de_teste,
    monkeypatch,
):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "chave-temporaria-de-testes-com-mais-de-32-bytes",
    )

    usuario_atendente = Usuario(
        nome="Atendente de Teste",
        email="atendente.finalizar@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=True,
    )
    unidade = Unidade(cidade="Natividade", uf="RJ")

    banco_de_teste.add_all([usuario_atendente, unidade])
    banco_de_teste.flush()

    banco_de_teste.add(
        FuncionarioUnidade(
            usuario_id=usuario_atendente.id,
            unidade_id=unidade.id,
            perfil="ATENDENTE",
        )
    )

    pedido = Pedido(
        unidade_id=unidade.id,
        canal_pedido="BALCAO",
        modalidade="RETIRADA",
        status=StatusPedido.PRONTO,
        total=Decimal("12.50"),
    )
    banco_de_teste.add(pedido)
    banco_de_teste.commit()

    token = create_access_token(
        subject=str(usuario_atendente.id)
    )
    response = client.post(
        f"/api/unidades/{unidade.id}/pedidos/{pedido.id}/finalizar",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["pedido_id"] == pedido.id
    assert response.json()["status"] == "FINALIZADO"

    banco_de_teste.refresh(pedido)
    assert pedido.status == StatusPedido.FINALIZADO

def test_cancelar_pedido_sem_pagamento(
    banco_de_teste,
    monkeypatch,
):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "chave-temporaria-de-testes-com-mais-de-32-bytes",
    )

    atendente = Usuario(
        nome="Atendente de Teste",
        email="atendente.cancelamento@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=True,
    )
    unidade = Unidade(cidade="Natividade", uf="RJ")

    banco_de_teste.add_all([atendente, unidade])
    banco_de_teste.flush()

    banco_de_teste.add(
        FuncionarioUnidade(
            usuario_id=atendente.id,
            unidade_id=unidade.id,
            perfil="ATENDENTE",
        )
    )

    pedido = Pedido(
        unidade_id=unidade.id,
        canal_pedido="BALCAO",
        modalidade="RETIRADA",
        status=StatusPedido.AGUARDANDO_PAGAMENTO,
        total=Decimal("12.50"),
    )
    banco_de_teste.add(pedido)
    banco_de_teste.commit()

    token = create_access_token(subject=str(atendente.id))
    response = client.post(
        f"/api/unidades/{unidade.id}/pedidos/{pedido.id}/cancelar",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["pedido_id"] == pedido.id
    assert response.json()["status_pedido"] == "CANCELADO"
    assert response.json()["status_pagamento"] is None

    banco_de_teste.refresh(pedido)
    assert pedido.status == StatusPedido.CANCELADO

    auditoria = (
        banco_de_teste.query(RegistroAuditoria)
        .filter_by(
            acao="CANCELAMENTO_PEDIDO",
            entidade="Pedido",
            entidade_id=str(pedido.id),
        )
        .one_or_none()
    )
    assert auditoria is not None
    assert auditoria.usuario_id == atendente.id
    assert auditoria.unidade_id == unidade.id

def test_cancelar_pedido_pago_estorna_pagamento_e_libera_reserva(
    banco_de_teste,
    monkeypatch,
):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "chave-temporaria-de-testes-com-mais-de-32-bytes",
    )

    atendente = Usuario(
        nome="Atendente de Teste",
        email="atendente.cancelamento.pago@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=True,
    )
    unidade = Unidade(cidade="Natividade", uf="RJ")
    produto = Produto(nome="Cuscuz", ativo=True)

    banco_de_teste.add_all([atendente, unidade, produto])
    banco_de_teste.flush()

    banco_de_teste.add(
        FuncionarioUnidade(
            usuario_id=atendente.id,
            unidade_id=unidade.id,
            perfil="ATENDENTE",
        )
    )

    produto_unidade = ProdutoUnidade(
        produto_id=produto.id,
        unidade_id=unidade.id,
        preco=Decimal("12.50"),
        status="ATIVO",
    )
    banco_de_teste.add(produto_unidade)
    banco_de_teste.flush()

    estoque = EstoqueProdutoUnidade(
        produto_unidade_id=produto_unidade.id,
        quantidade_fisica=5,
        quantidade_reservada=0,
    )
    banco_de_teste.add(estoque)
    banco_de_teste.commit()

    token = create_access_token(subject=str(atendente.id))
    headers = {"Authorization": f"Bearer {token}"}

    resposta_pedido = client.post(
        f"/api/unidades/{unidade.id}/pedidos",
        headers=headers,
        json={
            "itens": [
                {
                    "produto_unidade_id": produto_unidade.id,
                    "quantidade": 2,
                }
            ]
        },
    )
    assert resposta_pedido.status_code == 201
    pedido_id = resposta_pedido.json()["pedido_id"]

    resposta_pagamento = client.post(
        f"/api/unidades/{unidade.id}/pedidos/{pedido_id}/pagamentos",
        headers=headers,
    )
    assert resposta_pagamento.status_code == 201
    assert resposta_pagamento.json()["status_pagamento"] == "APROVADO"

    banco_de_teste.refresh(estoque)
    assert estoque.quantidade_reservada == 2

    resposta_cancelamento = client.post(
        f"/api/unidades/{unidade.id}/pedidos/{pedido_id}/cancelar",
        headers=headers,
    )

    assert resposta_cancelamento.status_code == 200
    assert resposta_cancelamento.json()["status_pedido"] == "CANCELADO"
    assert resposta_cancelamento.json()["status_pagamento"] == "ESTORNADO"

    banco_de_teste.refresh(estoque)
    assert estoque.quantidade_fisica == 5
    assert estoque.quantidade_reservada == 0

    pagamento = (
        banco_de_teste.query(Pagamento)
        .filter_by(pedido_id=pedido_id)
        .one()
    )
    assert pagamento.status == StatusPagamento.ESTORNADO

def test_nao_permite_cancelar_pedido_pronto(
    banco_de_teste,
    monkeypatch,
):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "chave-temporaria-de-testes-com-mais-de-32-bytes",
    )

    atendente = Usuario(
        nome="Atendente de Teste",
        email="atendente.pedido.pronto@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=True,
    )
    unidade = Unidade(cidade="Natividade", uf="RJ")

    banco_de_teste.add_all([atendente, unidade])
    banco_de_teste.flush()

    banco_de_teste.add(
        FuncionarioUnidade(
            usuario_id=atendente.id,
            unidade_id=unidade.id,
            perfil="ATENDENTE",
        )
    )

    pedido = Pedido(
        unidade_id=unidade.id,
        canal_pedido="BALCAO",
        modalidade="RETIRADA",
        status=StatusPedido.PRONTO,
        total=Decimal("12.50"),
    )
    banco_de_teste.add(pedido)
    banco_de_teste.commit()

    token = create_access_token(subject=str(atendente.id))
    response = client.post(
        f"/api/unidades/{unidade.id}/pedidos/{pedido.id}/cancelar",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 409

    banco_de_teste.refresh(pedido)
    assert pedido.status == StatusPedido.PRONTO

def test_cancelar_pedido_confirmado_sem_pagamento_aprovado_retorna_409(
    banco_de_teste,
    monkeypatch,
):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "chave-temporaria-de-testes-com-mais-de-32-bytes",
    )

    atendente = Usuario(
        nome="Atendente de Teste",
        email="atendente.confirmado.sem.pagamento@example.com",
        senha_hash=hash_password("senha-de-teste"),
        ativo=True,
    )
    unidade = Unidade(cidade="Natividade", uf="RJ")

    banco_de_teste.add_all([atendente, unidade])
    banco_de_teste.flush()

    banco_de_teste.add(
        FuncionarioUnidade(
            usuario_id=atendente.id,
            unidade_id=unidade.id,
            perfil="ATENDENTE",
        )
    )

    pedido = Pedido(
        unidade_id=unidade.id,
        canal_pedido="BALCAO",
        modalidade="RETIRADA",
        status=StatusPedido.CONFIRMADO,
        total=Decimal("12.50"),
    )
    banco_de_teste.add(pedido)
    banco_de_teste.commit()

    token = create_access_token(subject=str(atendente.id))
    response = client.post(
        f"/api/unidades/{unidade.id}/pedidos/{pedido.id}/cancelar",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 409

    banco_de_teste.refresh(pedido)
    assert pedido.status == StatusPedido.CONFIRMADO