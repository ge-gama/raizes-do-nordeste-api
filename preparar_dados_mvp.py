from decimal import Decimal

from sqlalchemy import select

from app.infrastructure.database import SessionLocal
from app.infrastructure.models import (
    EstoqueProdutoUnidade,
    FuncionarioUnidade,
    Pedido,
    Produto,
    ProdutoUnidade,
    Unidade,
    Usuario,
)
from app.infrastructure.security import hash_password


EMAIL_GERENTE = "mvp.gerente@example.com"
SENHA_GERENTE = "SenhaMvp123!"
CIDADE_UNIDADE = "Natividade"
UF_UNIDADE = "RJ"
NOME_PRODUTO = "Cuscuz MVP"
PRECO_PRODUTO = Decimal("10.00")
ESTOQUE_INICIAL = 5


def preparar_dados():
    with SessionLocal() as db:
        try:
            pedido_existente = db.scalar(select(Pedido.id).limit(1))
            if pedido_existente is not None:
                raise RuntimeError(
                    "Já existem pedidos no banco. "
                    "Reinicie o banco antes de preparar os dados do MVP."
                )

            unidade = db.scalar(
                select(Unidade).where(
                    Unidade.cidade == CIDADE_UNIDADE,
                    Unidade.uf == UF_UNIDADE,
                )
            )
            if unidade is None:
                unidade = Unidade(
                    cidade=CIDADE_UNIDADE,
                    uf=UF_UNIDADE,
                    status="ATIVA",
                )
                db.add(unidade)
                db.flush()

            gerente = db.scalar(
                select(Usuario).where(Usuario.email == EMAIL_GERENTE)
            )
            if gerente is None:
                gerente = Usuario(
                    nome="Gerente de demonstração",
                    email=EMAIL_GERENTE,
                    senha_hash=hash_password(SENHA_GERENTE),
                    ativo=True,
                )
                db.add(gerente)
                db.flush()

            vinculo = db.scalar(
                select(FuncionarioUnidade).where(
                    FuncionarioUnidade.usuario_id == gerente.id,
                    FuncionarioUnidade.unidade_id == unidade.id,
                )
            )
            if vinculo is None:
                db.add(
                    FuncionarioUnidade(
                        usuario_id=gerente.id,
                        unidade_id=unidade.id,
                        perfil="GERENTE",
                    )
                )
            else:
                vinculo.perfil = "GERENTE"

            produto = db.scalar(
                select(Produto).where(Produto.nome == NOME_PRODUTO)
            )
            if produto is None:
                produto = Produto(
                    nome=NOME_PRODUTO,
                    descricao="Produto fictício para o teste integrado do MVP.",
                    ativo=True,
                )
                db.add(produto)
                db.flush()

            produto_unidade = db.scalar(
                select(ProdutoUnidade).where(
                    ProdutoUnidade.produto_id == produto.id,
                    ProdutoUnidade.unidade_id == unidade.id,
                )
            )
            if produto_unidade is None:
                produto_unidade = ProdutoUnidade(
                    produto_id=produto.id,
                    unidade_id=unidade.id,
                    preco=PRECO_PRODUTO,
                    status="ATIVO",
                )
                db.add(produto_unidade)
                db.flush()
            else:
                produto_unidade.preco = PRECO_PRODUTO
                produto_unidade.status = "ATIVO"

            estoque = db.scalar(
                select(EstoqueProdutoUnidade).where(
                    EstoqueProdutoUnidade.produto_unidade_id
                    == produto_unidade.id
                )
            )
            if estoque is None:
                estoque = EstoqueProdutoUnidade(
                    produto_unidade_id=produto_unidade.id,
                    quantidade_fisica=ESTOQUE_INICIAL,
                    quantidade_reservada=0,
                )
                db.add(estoque)
            else:
                estoque.quantidade_fisica = ESTOQUE_INICIAL
                estoque.quantidade_reservada = 0

            db.commit()
            print("Dados fictícios do MVP preparados.")
            print(f"Unidade: {CIDADE_UNIDADE}/{UF_UNIDADE} (ID {unidade.id})")
            print(f"Usuário gerente: {EMAIL_GERENTE}")
            print(f"Produto: {NOME_PRODUTO} (vínculo ID {produto_unidade.id})")
            print(f"Estoque inicial: {ESTOQUE_INICIAL}")

        except Exception:
            db.rollback()
            raise


if __name__ == "__main__":
    preparar_dados()