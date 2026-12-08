from pathlib import Path
import subprocess
import sys


DIRETORIO_PROJETO = Path(__file__).resolve().parent
ARQUIVO_BANCO = DIRETORIO_PROJETO / "raizes.db"
ARQUIVO_ALEMBIC = DIRETORIO_PROJETO / "alembic.ini"
CONFIRMACAO_EXATA = "APAGAR raizes.db"


def main():
    if not ARQUIVO_ALEMBIC.is_file():
        raise SystemExit(
            f"Não encontrei alembic.ini em: {DIRETORIO_PROJETO}"
        )

    print("ATENÇÃO: esta operação apagará todos os dados de raizes.db.")
    print("Feche a API e qualquer processo que possa estar usando o banco.")
    confirmacao = input(
        f'Digite "{CONFIRMACAO_EXATA}" para continuar: '
    )

    if confirmacao != CONFIRMACAO_EXATA:
        print("Operação cancelada. O banco não foi apagado.")
        return

    if ARQUIVO_BANCO.exists():
        try:
            ARQUIVO_BANCO.unlink()
        except PermissionError as erro:
            raise SystemExit(
                "Não foi possível apagar raizes.db. "
                "Feche a API e os processos que usam o banco e tente novamente."
            ) from erro

    print("Banco anterior removido, se existia.")
    print("Aplicando as migrations do Alembic...")

    try:
        subprocess.run(
            [
                sys.executable,
                "-m",
                "alembic",
                "upgrade",
                "head",
            ],
            cwd=DIRETORIO_PROJETO,
            check=True,
        )
    except subprocess.CalledProcessError as erro:
        raise SystemExit(
            "A aplicação das migrations falhou. "
            "Confira a mensagem do Alembic antes de continuar."
        ) from erro

    print("Banco raizes.db recriado e migrations aplicadas.")


if __name__ == "__main__":
    main()