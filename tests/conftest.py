import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.infrastructure.database import Base, get_db


@pytest.fixture(autouse=True)
def banco_de_teste():
    engine_teste = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    SessaoTeste = sessionmaker(
        bind=engine_teste,
        autoflush=False,
        autocommit=False,
    )

    Base.metadata.create_all(bind=engine_teste)

    def substituir_get_db():
        with SessaoTeste() as sessao:
            yield sessao

    app.dependency_overrides[get_db] = substituir_get_db
    sessao_teste = SessaoTeste()

    try:
        yield sessao_teste
    finally:
        app.dependency_overrides.clear()
        sessao_teste.close()
        Base.metadata.drop_all(bind=engine_teste)
        engine_teste.dispose()