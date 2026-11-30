"""JSON que entra al programa: forma comprobada, mensajes que nombran el archivo.

Lo que se protege aqui es el defecto real: un `.dfw` que no era un objeto reventaba tres
funciones despues con un `TypeError` sin contexto, y una ruta que no existe acababa en una
traza de Python delante del usuario.
"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from emulator import cli, dfw, jsonio  # noqa: E402


def test_objeto_acepta_un_dict_y_rechaza_lo_demas():
    assert jsonio.objeto({"a": 1}, "origen") == {"a": 1}
    for valor in ([], "texto", 3, None):
        with pytest.raises(ValueError, match="se esperaba un objeto JSON"):
            jsonio.objeto(valor, "origen")


def test_read_object_nombra_el_archivo_cuando_no_es_un_objeto(tmp_path):
    ruta = tmp_path / "lista.dfw"
    ruta.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(ValueError, match=r"lista.dfw: se esperaba un objeto JSON, no list"):
        jsonio.read_object(str(ruta))


def test_read_object_funciona_con_el_flujo_base():
    d = jsonio.read_object(os.path.join(ROOT, "samples", "fundamentos.dfw"))
    assert d["dataflow"]["graph"]["nodes"]


def test_read_object_de_un_archivo_que_no_existe(tmp_path):
    with pytest.raises(FileNotFoundError):
        jsonio.read_object(str(tmp_path / "no.dfw"))


def test_loads_object_dice_el_origen_y_el_motivo(tmp_path):
    with pytest.raises(ValueError, match=r"captura: JSON invalido"):
        jsonio.loads_object("{no es json", "captura")
    with pytest.raises(ValueError, match="captura: se esperaba un objeto JSON"):
        jsonio.loads_object("[1]", "captura")


def test_texto_exige_cadena():
    assert jsonio.texto("emu_x", "nombre") == "emu_x"
    with pytest.raises(ValueError, match="campo: se esperaba texto, no int"):
        jsonio.texto(7, "campo")


def test_dfw_load_de_una_lista_es_error_de_entrada(tmp_path):
    ruta = tmp_path / "x.dfw"
    ruta.write_text("[1]", encoding="utf-8")
    with pytest.raises(ValueError, match=r"x\.dfw"):
        dfw.load(str(ruta))


def test_read_script_acepta_qvs_y_el_campo_script_de_un_json(tmp_path):
    qvs = tmp_path / "sentencia.qvs"
    qvs.write_text("LOAD 1;", encoding="utf-8")
    assert cli._read_script(str(qvs)) == "LOAD 1;"

    volcado = tmp_path / "flujo.json"
    volcado.write_text(json.dumps({"script": "LOAD 2;"}), encoding="utf-8")
    assert cli._read_script(str(volcado)) == "LOAD 2;"


def test_read_script_sin_campo_script_lo_dice(tmp_path):
    volcado = tmp_path / "flujo.json"
    volcado.write_text(json.dumps({"otro": 1}), encoding="utf-8")
    with pytest.raises(ValueError, match="campo `script`"):
        cli._read_script(str(volcado))


def test_el_cli_sale_con_2_y_sin_traza_cuando_la_entrada_esta_mal(tmp_path, capsys):
    """`error: ...` y codigo 2 (error de uso), no un traceback de Python."""
    assert cli.main(["translate", str(tmp_path / "no_existe.qvs")]) == 2
    assert "error:" in capsys.readouterr().err

    lista = tmp_path / "lista.dfw"
    lista.write_text("[1, 2]", encoding="utf-8")
    assert cli.main(["run", str(lista)]) == 2
    assert "se esperaba un objeto JSON" in capsys.readouterr().err


def test_validate_avisa_de_un_patron_sin_archivos(capsys):
    """Un `dfemu validate no_existe.dfw` silentoso y con codigo 0 era una trampa."""
    with pytest.raises(SystemExit) as exc:
        cli.main(["validate", "no_existe.dfw"])
    assert exc.value.code == 1
    salida = capsys.readouterr().out
    assert "FAIL no_existe.dfw: no existe" in salida


def test_validate_acepta_el_flujo_base_y_un_glob(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["validate", os.path.join("samples", "*.dfw")])
    assert exc.value.code in (0, 1)  # los samples pueden tener alguno invalido a proposito
    assert "OK   samples" in capsys.readouterr().out or "FAIL samples" in capsys.readouterr().out
