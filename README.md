# raizes-do-nordeste-api
API do projeto multidisciplinar Rede Raízes do Nordeste

## Preparar o banco e executar o teste integrado do MVP

O teste integrado usa o banco SQLite local `raizes.db` e percorre a criação de um pedido, o pagamento mock aprovado e o início do preparo. Após cada etapa, o teste consulta e exibe os dados persistidos no banco.


### Preparação do ambiente

Na pasta raiz do projeto, ative o ambiente virtual e instale as dependências:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r .\requirements.txt
```

Se o prompt já mostrar (.venv), o ambiente virtual está ativo.


### Primeira execução

Primeiramente verifique se não tem nenhum processo aberto utilizando `raizes.db`; depois, execute os comandos abaixo na ordem indicada:

1. Criar o banco e aplicar as migrations:

```powershell
   python -m alembic upgrade head
```

2. Cadastrar os dados fictícios necessários ao teste:

```powershell
   python .\preparar_dados_mvp.py
```

Esse comando prepara a unidade, o usuário gerente, o produto e o estoque inicial de 5 unidades.

3. Executar o teste e exibir os dados consultados no banco:

```powershell
   python -m pytest -s -q .\tests\test_fluxo_mvp.py
```


### O que o teste verifica:

• O pedido é criado com o canal BALCAO, status AGUARDANDO_PAGAMENTO e total 20.00.

• O pagamento mock é aprovado e o status do pedido passa para CONFIRMADO.

• Duas unidades ficam reservadas, sem redução imediata do estoque físico.

• Ao iniciar o preparo, o pedido passa para EM_PREPARO.

• A baixa definitiva reduz o estoque físico de 5 para 3, e o estoque reservado volta a 0.

• As movimentações de reserva e baixa definitiva ficam registradas no banco.

### Para repetir a demonstração:

O teste altera os dados do banco e espera encontrar o estoque inicial preparado. Para executá-lo novamente, precisa reiniciar o banco e reaplicar as migrations, para isso execute:

```powershell
   python .\reiniciar_banco_mvp.py
```

Esse script apaga todos os dados existentes em `raizes.db`. Para confirmar, digite exatamente `APAGAR raizes.db` quando solicitado.

Agora basta repetir as etapas 2 e 3 novamente:
2. `python .\preparar_dados_mvp.py`
3. `python -m pytest -s -q .\tests\test_fluxo_mvp.py`

Não execute o teste novamente sobre o banco já alterado sem reiniciá-lo e preparar os dados outra vez.