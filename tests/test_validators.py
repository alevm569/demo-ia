import pytest

from app.validators.identificacion import TipoDocumento, validar_documento
from app.validators.texto import limpiar_nombre, limpiar_texto_libre


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("  María   José ", "María José"),
        ("José<script>alert(1)</script> Pérez", "José alert Pérez"),
        ("Ñandú_Peña#3", "Ñandú Peña"),
        ("O'Brien-Smith", "O'Brien-Smith"),
        (" -Ana. ", "Ana"),
        ("Ana​Luisa", "AnaLuisa"),
    ],
)
def test_limpiar_nombre(entrada, esperado):
    assert limpiar_nombre(entrada) == esperado


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("Hola\t\n  mundo", "Hola mundo"),
        ("<b>quiero</b> una cuenta!", "quiero una cuenta!"),
        ("a {b} `c` \\d", "a b c d"),
        ("¿Precio? 50% $10, ok.", "¿Precio? 50% $10, ok."),
    ],
)
def test_limpiar_texto_libre(entrada, esperado):
    assert limpiar_texto_libre(entrada) == esperado


def test_limpieza_ignora_no_strings():
    assert limpiar_nombre(123) == 123
    assert limpiar_texto_libre(None) is None


@pytest.mark.parametrize("numero", ["1712345678", " 171234567-8 ", "171.234.5678"])
def test_cedula_valida(numero):
    assert validar_documento(TipoDocumento.cedula, numero) == "1712345678"


@pytest.mark.parametrize(
    ("numero", "error"),
    [
        ("12345", "10 dígitos"),
        ("17123456789", "10 dígitos"),
        ("17123A5678", "solo dígitos"),
        ("", "solo dígitos"),
    ],
)
def test_cedula_invalida(numero, error):
    with pytest.raises(ValueError, match=error):
        validar_documento(TipoDocumento.cedula, numero)
