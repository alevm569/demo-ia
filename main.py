from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI()


class Pregunta(BaseModel):
    texto: str


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ask")
def ask(p: Pregunta):
    return {"respuesta": f"Recibí: {p.texto}"}



@app.get("/ask")
def ask_get(texto: str):
    return {"respuesta": f"Recibí: {texto}"}
