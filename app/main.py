from fastapi import FastAPI

app = FastAPI(title="Raízes do Nordeste API")


@app.get("/")
def inicio():
    return {"mensagem": "API Raízes do Nordeste está funcionando"}