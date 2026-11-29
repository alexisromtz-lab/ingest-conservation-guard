"""`action.yml` es una segunda superficie del mismo comando.

Un action que nombra una bandera que el CLI no tiene no falla aquí: falla en el CI del
cliente que copió la línea. Sin PyYAML —el paquete no tiene dependencias— se leen las
opciones con una expresión regular y se comparan contra el parser real, que es la única
declaración de la superficie.

El texto del action no es el action: el último bloque lo ejecuta de verdad. Un YAML que
nombra bien las banderas y se traga el RC es indistinguible de una guarda que aprueba
todo, y ninguna expresión regular lo ve.
"""
from __future__ import annotations

import os
import pathlib
import re
import shutil
import subprocess
import tempfile

import pytest

from ingest_conservation_guard.cli import _parser

RAIZ = pathlib.Path(__file__).resolve().parents[1]
ACCION = (RAIZ / "action.yml").read_text(encoding="utf-8")

BANDERA = re.compile(r"(?<![\w-])--[a-z][a-z-]*")
ENTRADA = re.compile(r"^  ([a-z][a-z-]*):\s*$", re.MULTILINE)


def _banderas() -> set[str]:
    return {s for a in _parser()._actions for s in a.option_strings
            if s not in ("-h", "--help")}


def _posicionales() -> set[str]:
    return {a.dest for a in _parser()._actions if not a.option_strings}


def _entradas() -> set[str]:
    seccion = ACCION.split("\ninputs:\n", 1)[1].split("\noutputs:\n", 1)[0]
    return set(ENTRADA.findall(seccion))


def test_toda_bandera_nombrada_en_el_action_existe_en_el_cli() -> None:
    nombradas = set(BANDERA.findall(ACCION))
    assert nombradas, "action.yml no invoca ninguna bandera: no es lector de nada"
    desconocidas = nombradas - _banderas()
    assert not desconocidas, "action.yml nombra banderas que el CLI no tiene: %s" % sorted(desconocidas)


def test_el_action_expone_toda_opcion_del_cli_como_entrada() -> None:
    """Una capacidad del CLI sin entrada en el action es una capacidad que el cliente no puede invocar."""
    esperadas = {b[2:] for b in _banderas()} | _posicionales()
    faltan = esperadas - _entradas()
    assert not faltan, "el action no expone: %s" % sorted(faltan)


def test_ninguna_entrada_del_action_inventa_una_bandera() -> None:
    legitimas = {b[2:] for b in _banderas()} | _posicionales()
    inventadas = _entradas() - legitimas
    assert not inventadas, "entradas sin bandera en el CLI: %s" % sorted(inventadas)


def test_ninguna_entrada_queda_sin_usar() -> None:
    for clave in sorted(_entradas()):
        env = "IN_%s" % clave.upper().replace("-", "_")
        assert env in ACCION, "la entrada `%s` no alimenta ningún argumento (%s)" % (clave, env)


def test_el_action_no_se_traga_el_codigo_de_salida() -> None:
    """Una guarda que siempre devuelve 0 es indistinguible de no tener guarda."""
    assert "exit-code:" in ACCION, "el action no publica el código de salida"
    assert re.search(r"exit\s+\"?\$\{rc\}\"?", ACCION), \
        "el paso tiene que terminar con el RC de la guarda, no con el de un comando intermedio"


def _bloque_run() -> str:
    """El cuerpo del único `run: |`, desangrado, tal como lo ejecutaría el runner."""
    lineas = ACCION.splitlines(keepends=True)
    inicio = next(i for i, l in enumerate(lineas) if l.strip() == "run: |")
    cuerpo: list[str] = []
    for linea in lineas[inicio + 1:]:
        if linea.strip() == "":
            cuerpo.append(linea)
            continue
        sangria = len(linea) - len(linea.lstrip(" "))
        if sangria < 6:
            break
        cuerpo.append(linea[6:])
    return "".join(cuerpo)


def _ejecutar(**entradas: str) -> tuple[int, str | None, str]:
    """Corre el bloque real con el mismo contrato de entorno que usa el runner."""
    if shutil.which("bash") is None:
        pytest.skip("sin bash no hay forma de ejecutar el bloque del action")
    salida = pathlib.Path(tempfile.mkstemp(suffix=".txt")[1])
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "PYTHONPATH": str(RAIZ / "src"),
        "GITHUB_OUTPUT": str(salida),
        "IN_CASO": "todos",
        "IN_RECEIPT": "",
        "IN_CLAVE": "",
        "IN_CRUDO": "",
        "IN_VALIDAR": "",
        "IN_SIN_CLAVES": "false",
        "IN_EXPORT": "",
        "IN_JSON": "true",
    }
    env.update({"IN_" + k.upper().replace("-", "_"): v for k, v in entradas.items()})
    proc = subprocess.run(["bash", "-c", _bloque_run()], cwd=str(RAIZ), env=env,
                          capture_output=True, text=True)
    publicado = re.search(r"exit-code=(\d+)", salida.read_text(encoding="utf-8"))
    salida.unlink()
    return proc.returncode, (publicado.group(1) if publicado else None), proc.stderr


@pytest.mark.parametrize("entradas, esperado", [
    ({"caso": "sku-completa"}, 0),
    ({"caso": "sku"}, 1),
    ({"caso": "ruptura"}, 4),
    ({"receipt": "tests/fixtures/export-vacio.csv",
      "clave": "telefono:digitos:ultimos10"}, 2),
    ({"receipt": "tests/fixtures/migracion.csv"}, 2),
])
def test_el_action_devuelve_el_rc_de_la_guarda(entradas: dict[str, str], esperado: int) -> None:
    """Los cuatro códigos tienen que salir del action, no sólo del módulo."""
    rc, publicado, err = _ejecutar(**entradas)
    assert rc == esperado, f"rc={rc} esperado={esperado}: {err}"
    assert publicado == str(esperado), f"exit-code={publicado} esperado={esperado}"


def test_el_action_escribe_el_recibo_de_exportacion(tmp_path: pathlib.Path) -> None:
    destino = tmp_path / "imagen.csv"
    rc, publicado, err = _ejecutar(receipt="tests/fixtures/migracion.csv",
                                   clave="telefono:digitos:ultimos10",
                                   export=str(destino))
    assert rc == 1, f"el export no debe cambiar el veredicto: rc={rc} {err}"
    assert publicado == "1"
    assert destino.exists() and destino.read_text(encoding="utf-8").strip()
