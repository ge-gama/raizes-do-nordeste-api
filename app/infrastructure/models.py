from datetime import datetime
from decimal import Decimal
from enum import Enum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database import Base

class OrigemMovimentacaoEstoque(str, Enum):
    AUTOMATICA = "AUTOMATICA"
    MANUAL = "MANUAL"

class StatusPedido(str, Enum):
    AGUARDANDO_PAGAMENTO = "AGUARDANDO_PAGAMENTO"
    CONFIRMADO = "CONFIRMADO"
    EM_PREPARO = "EM_PREPARO"
    PRONTO = "PRONTO"
    FINALIZADO = "FINALIZADO"
    CANCELADO = "CANCELADO"

class StatusPagamento(str, Enum):
    PENDENTE = "PENDENTE"
    APROVADO = "APROVADO"
    RECUSADO = "RECUSADO"
    FALHA = "FALHA"
    ESTORNADO = "ESTORNADO"

class TipoMovimentacaoEstoque(Enum):
    ENTRADA = "ENTRADA"
    RESERVA = "RESERVA"
    LIBERACAO_RESERVA = "LIBERACAO_RESERVA"
    BAIXA_DEFINITIVA = "BAIXA_DEFINITIVA"
    AJUSTE = "AJUSTE"

class ResultadoPagamentoMock(str, Enum):
    APROVADO = "APROVADO"
    RECUSADO = "RECUSADO"
    FALHA = "FALHA"

class CanalPedido(str, Enum):
    APP = "APP"
    WEB = "WEB"
    TOTEM = "TOTEM"
    BALCAO = "BALCAO"
    PICKUP = "PICKUP"


class Unidade(Base):
    __tablename__ = "unidades"

    id: Mapped[int] = mapped_column(primary_key=True)
    cidade: Mapped[str] = mapped_column(String(100), nullable=False)
    uf: Mapped[str] = mapped_column(String(2), nullable=False)
    status: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default="ATIVA",
    )

class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        unique=True,
    )
    senha_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    ativo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

class FuncionarioUnidade(Base):
    __tablename__ = "funcionarios_unidades"

    __table_args__ = (
        UniqueConstraint(
            "usuario_id",
            "unidade_id",
            name="uq_funcionario_usuario_unidade",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id"),
        nullable=False,
    )
    unidade_id: Mapped[int] = mapped_column(
        ForeignKey("unidades.id"),
        nullable=False,
    )
    perfil: Mapped[str] = mapped_column(String(20), nullable=False)

class Produto(Base):
    __tablename__ = "produtos"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(120), nullable=False)
    descricao: Mapped[str | None] = mapped_column(Text, nullable=True)
    ativo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

class ProdutoUnidade(Base):
    __tablename__ = "produtos_unidades"

    __table_args__ = (
        UniqueConstraint(
            "produto_id",
            "unidade_id",
            name="uq_produto_unidade",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    produto_id: Mapped[int] = mapped_column(
        ForeignKey("produtos.id"),
        nullable=False,
    )
    unidade_id: Mapped[int] = mapped_column(
        ForeignKey("unidades.id"),
        nullable=False,
    )
    preco: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="ATIVO",
    )

class ProdutoObrigatorioUnidade(Base):
    __tablename__ = "produtos_obrigatorios_unidades"

    produto_id: Mapped[int] = mapped_column(
        ForeignKey("produtos.id"),
        primary_key=True,
    )
    unidade_id: Mapped[int] = mapped_column(
        ForeignKey("unidades.id"),
        primary_key=True,
    )

class EstoqueProdutoUnidade(Base):
    __tablename__ = "estoque_produtos_unidades"

    __table_args__ = (
        UniqueConstraint(
            "produto_unidade_id",
            name="uq_estoque_produto_unidade",
        ),
        CheckConstraint(
            "quantidade_fisica >= 0",
            name="ck_estoque_quantidade_fisica_nao_negativa",
        ),
        CheckConstraint(
            "quantidade_reservada >= 0 AND quantidade_reservada <= quantidade_fisica",
            name="ck_estoque_reserva_valida",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    produto_unidade_id: Mapped[int] = mapped_column(
        ForeignKey("produtos_unidades.id"),
        nullable=False,
    )
    quantidade_fisica: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )
    quantidade_reservada: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

class Pedido(Base):
    __tablename__ = "pedidos"

    id: Mapped[int] = mapped_column(primary_key=True)

    unidade_id: Mapped[int] = mapped_column(
        ForeignKey("unidades.id"),
        nullable=False,
    )

    # Cliente está fora do schema do MVP, por isso não há chave estrangeira.
    cliente_id: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    canal_pedido: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    modalidade: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    status: Mapped[StatusPedido] = mapped_column(
        SAEnum(StatusPedido, name="status_pedido", native_enum=False),
        nullable=False,
        default=StatusPedido.AGUARDANDO_PAGAMENTO,
    )

    total: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
        default=Decimal("0.00"),
    )

    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

class ItemPedido(Base):
    __tablename__ = "itens_pedido"

    __table_args__ = (
        CheckConstraint(
            "quantidade > 0",
            name="ck_item_pedido_quantidade_positiva",
        ),
        CheckConstraint(
            "preco_unitario >= 0",
            name="ck_item_pedido_preco_nao_negativo",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    pedido_id: Mapped[int] = mapped_column(
        ForeignKey("pedidos.id"),
        nullable=False,
    )

    produto_unidade_id: Mapped[int] = mapped_column(
        ForeignKey("produtos_unidades.id"),
        nullable=False,
    )

    nome_produto: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    quantidade: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    preco_unitario: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

class Pagamento(Base):
    __tablename__ = "pagamentos"

    __table_args__ = (
        CheckConstraint(
            "valor >= 0",
            name="ck_pagamento_valor_nao_negativo",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    pedido_id: Mapped[int] = mapped_column(
        ForeignKey("pedidos.id"),
        nullable=False,
    )

    status: Mapped[StatusPagamento] = mapped_column(
        SAEnum(StatusPagamento, name="status_pagamento", native_enum=False),
        nullable=False,
        default=StatusPagamento.PENDENTE,
    )

    valor: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    # Armazena somente o identificador da transação do mock, nunca dados de cartão.
    referencia_externa: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

class PagamentoMockFixture(Base):
    __tablename__ = "pagamentos_mock_fixtures"
    __table_args__ = (
        UniqueConstraint(
            "pedido_id",
            "tentativa_numero",
            name="uq_pagamento_mock_fixture_pedido_tentativa",
        ),
        CheckConstraint(
            "tentativa_numero > 0",
            name="ck_pagamento_mock_fixture_tentativa_positiva",
        ),
        CheckConstraint(
            "resultado IN ('APROVADO', 'RECUSADO', 'FALHA')",
            name="ck_pagamento_mock_fixture_resultado_valido",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    pedido_id: Mapped[int] = mapped_column(
        ForeignKey("pedidos.id"),
        nullable=False,
    )
    tentativa_numero: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    resultado: Mapped[ResultadoPagamentoMock] = mapped_column(
        SAEnum(
            ResultadoPagamentoMock,
            name="status_pagamento_mock_fixture",
            native_enum=False,
        ),
        nullable=False,
    )

class MovimentacaoEstoque(Base):
    __tablename__ = "movimentacoes_estoque"

    __table_args__ = (
        CheckConstraint(
            "quantidade > 0",
            name="ck_movimentacao_estoque_quantidade_positiva",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    produto_unidade_id: Mapped[int] = mapped_column(
        ForeignKey("produtos_unidades.id"),
        nullable=False,
    )

    tipo: Mapped[TipoMovimentacaoEstoque] = mapped_column(
        SAEnum(
            TipoMovimentacaoEstoque,
            name="tipo_movimentacao_estoque",
            native_enum=False,
        ),
        nullable=False,
    )

    origem: Mapped[OrigemMovimentacaoEstoque] = mapped_column(
        SAEnum(
            OrigemMovimentacaoEstoque,
            name="origem_movimentacao_estoque",
            native_enum=False,
        ),
        nullable=False,
    )

    quantidade: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    pedido_id: Mapped[int | None] = mapped_column(
        ForeignKey("pedidos.id"),
        nullable=True,
    )

    item_pedido_id: Mapped[int | None] = mapped_column(
        ForeignKey("itens_pedido.id"),
        nullable=True,
    )

    responsavel_id: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id"),
        nullable=True,
    )

    motivo: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

class RegistroAuditoria(Base):
    __tablename__ = "registros_auditoria"

    id: Mapped[int] = mapped_column(primary_key=True)

    usuario_id: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id"),
        nullable=True,
    )

    unidade_id: Mapped[int | None] = mapped_column(
        ForeignKey("unidades.id"),
        nullable=True,
    )

    acao: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    entidade: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    entidade_id: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    detalhes: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )