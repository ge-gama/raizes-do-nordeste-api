from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import exigir_perfil
from app.infrastructure.database import get_db
from app.infrastructure.models import FuncionarioUnidade, Usuario


router = APIRouter()


@router.get("/unidades/{unidade_id}/funcionarios")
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