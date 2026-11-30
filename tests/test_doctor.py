"""`dfemu doctor`: informe del entorno sin filtrar secretos, y código de salida según lo que falte."""
import os
import sys

import pytest

from emulator import bridge, doctor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def runner(rc_version=0, rc_context=0, contexto="ctx-a\n"):
    def falso(args):
        if args[:1] == ["version"]:
            return rc_version, "4.0.0", "" if rc_version == 0 else "bloqueado por politica"
        if args[:2] == ["context", "list"]:
            return rc_context, contexto, "" if rc_context == 0 else "no hay contexto"
        return 0, "", ""

    return falso


def test_python_actual_cumple():
    assert doctor.check_python().estado == doctor.OK


def test_sin_cli_de_qlik_falta_y_dice_como_arreglarlo(monkeypatch):
    monkeypatch.setattr(doctor.shutil, "which", lambda exe: None)
    monkeypatch.setattr(doctor.os.path, "isfile", lambda p: False)
    r = doctor.check_qlik(runner())
    assert r.estado == doctor.FALTA and "setup" in r.arreglo


def test_cli_bloqueada_por_politica_se_reporta_como_falta(monkeypatch):
    monkeypatch.setattr(doctor.shutil, "which", lambda exe: exe)
    r = doctor.check_qlik(runner(rc_version=5))
    assert r.estado == doctor.FALTA and "firmado" in r.arreglo


def test_contexto_vacio_falta_y_con_entradas_pasa():
    assert doctor.check_contexto(runner(contexto="")).estado == doctor.FALTA
    ok = doctor.check_contexto(runner(contexto="uno\ndos\n"))
    assert ok.estado == doctor.OK and "2" in ok.detalle


def test_el_informe_no_imprime_el_host_del_tenant(monkeypatch, capsys):
    """El host del tenant no puede salir en el informe: se sustituye por <tenant>/<host>."""
    def runner_filtrado(args):
        return 4, "", "error en https://midominio.qlikcloud.com/api/v1/items para mi-tenant.qlikcloud.com"

    monkeypatch.setattr(doctor.shutil, "which", lambda exe: exe)
    code = doctor.run(online=False, root=ROOT, env={"DFEMU_SPACE_ID": "x" * 24}, runner=runner_filtrado)
    salida = capsys.readouterr().out
    assert code == 1  # falta el flujo base? no: falta qlik? lo que falle debe verse
    assert "midominio" not in salida and "qlikcloud.com" not in salida


def test_sin_espacio_de_pruebas_el_informe_falla(monkeypatch, capsys):
    monkeypatch.setattr(doctor.shutil, "which", lambda exe: exe)
    monkeypatch.setattr(doctor.os.path, "isfile", lambda p: True)
    code = doctor.run(online=False, root=ROOT, env={}, runner=runner())
    salida = capsys.readouterr().out
    assert code == 1
    assert "[FALTA] espacio de pruebas" in salida
    assert "dfemu setup" in salida


def test_el_espacio_por_omision_no_cuenta_como_configurado():
    espacio, base = doctor.check_config({})
    assert espacio.estado == doctor.FALTA and base.estado == doctor.AVISO
    # el placeholder del repo tampoco vale como configurado
    espacio, _ = doctor.check_config({"DFEMU_SPACE_ID": "0" * 24, "DFEMU_BASE_APP": "1" * 24})
    assert espacio.estado == doctor.FALTA


def test_todo_configurado_sale_en_verde(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(doctor.shutil, "which", lambda exe: exe)
    monkeypatch.setattr(doctor.os.path, "isfile", lambda p: True)
    (tmp_path / "samples").mkdir()
    (tmp_path / "samples" / "uno.dfw").write_text("{}", encoding="utf-8")
    env = {"DFEMU_SPACE_ID": "a" * 24, "DFEMU_BASE_APP": "b" * 24}
    assert doctor.run(online=False, root=tmp_path, env=env, runner=runner()) == 0
    assert "todo lo obligatorio en orden" in capsys.readouterr().out


def test_tenant_caido_se_informa_sin_traza():
    class RemoteRoto:
        def list_dataflows(self):
            raise bridge.BridgeError("GET v1/items falló (rc=1): 401 en https://x.qlikcloud.com")

    r = doctor.check_tenant(RemoteRoto())
    assert r.estado == doctor.FALTA and "401" in r.detalle and "qlikcloud.com" not in r.detalle


def test_el_cli_expone_doctor():
    import subprocess

    p = subprocess.run([sys.executable, "-m", "emulator.cli", "doctor", "--help"],
                       cwd=ROOT, capture_output=True, text=True)
    assert p.returncode == 0 and "--online" in p.stdout


@pytest.mark.parametrize("texto", ["https://a.qlikcloud.com/x", "mi-tenant.qlikcloud.com"])
def test_sin_host_quita_urls_y_hosts(texto):
    assert "qlikcloud" not in doctor._sin_host(texto)
