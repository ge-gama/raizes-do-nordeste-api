from getpass import getpass

from sqlalchemy import select

from app.infrastructure.database import SessionLocal
from app.infrastructure.models import Usuario
from app.infrastructure.security import hash_password


nome = input("Nome: ").strip()
email = input("Email: ").strip().lower()
senha = getpass("Senha: ")

db = SessionLocal()

try:
    usuario_existente = db.scalar(
        select(Usuario).where(Usuario.email == email)
    )

    if usuario_existente:
        print("Já existe um usuário com esse email.")
    else:
        usuario = Usuario(
            nome=nome,
            email=email,
            senha_hash=hash_password(senha),
            ativo=True,
        )
        db.add(usuario)
        db.commit()
        print("Usuário de teste criado.")
except Exception:
    db.rollback()
    raise
finally:
    db.close()