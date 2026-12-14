from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(prefix="/ask", tags=["ask"])


class Pregunta(BaseModel):
    texto: str


@router.post("")
def ask(p: Pregunta):
    return {"respuesta": f"Recibí: {p.texto}"}


@router.get("")
def ask_get(texto: str):
    return {"respuesta": f"Recibí: {texto}"}
