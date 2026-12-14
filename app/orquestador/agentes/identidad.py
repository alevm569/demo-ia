"""Validador de identidades (simulado): puntaje por verificaciones de la cédula."""
from app.orquestador.agentes.base import Entrada, Reglas, ResultadoAgente

PROVINCIAS_VALIDAS = {f"{n:02d}" for n in range(1, 25)} | {"30"}
COEFICIENTES = (2, 1, 2, 1, 2, 1, 2, 1, 2)


def formato_10_digitos(cedula: str) -> bool:
    return len(cedula) == 10 and cedula.isdigit()


def provincia_valida(cedula: str) -> bool:
    return formato_10_digitos(cedula) and cedula[:2] in PROVINCIAS_VALIDAS


def digito_verificador(cedula: str) -> bool:
    """Algoritmo módulo 10 de la cédula ecuatoriana."""
    if not formato_10_digitos(cedula):
        return False
    suma = 0
    for digito, coeficiente in zip(cedula[:9], COEFICIENTES):
        producto = int(digito) * coeficiente
        suma += producto - 9 if producto > 9 else producto
    return (10 - suma % 10) % 10 == int(cedula[9])


VERIFICACIONES = {
    "formato_10_digitos": formato_10_digitos,
    "provincia_valida": provincia_valida,
    "digito_verificador": digito_verificador,
}


def ejecutar(entrada: Entrada, reglas: Reglas) -> ResultadoAgente:
    cedula = entrada["numero_id"]
    umbral = reglas["umbral_confianza"]

    analisis = []
    for nombre, peso in reglas["verificaciones"].items():
        cumple = VERIFICACIONES[nombre](cedula)
        analisis.append(
            {"regla": nombre, "cumple": cumple, "peso": peso, "aporte": peso if cumple else 0.0}
        )
    confianza = round(sum(a["aporte"] for a in analisis), 4)
    salida = {"confianza": confianza, "verificado": confianza >= umbral}

    if confianza >= umbral:
        return ResultadoAgente(salida=salida, analisis=analisis)

    # La primera verificación fallida (en el orden de reglas.json) es la causa raíz.
    fallidas = [a for a in analisis if not a["cumple"]]
    return ResultadoAgente(
        salida=salida,
        analisis=analisis,
        escalar=True,
        motivo=(
            f"Confianza de identidad {confianza} menor al umbral {umbral}; "
            f"falló '{fallidas[0]['regla']}'"
        ),
        detonante=fallidas[0],
        soporte=fallidas[1:],
    )
