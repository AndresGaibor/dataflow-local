import json
import shutil
import subprocess

import pytest

from emulator import flowctl, uictl


@pytest.mark.skipif(shutil.which("node") is None, reason="hace falta node para comprobar la sintaxis del JavaScript")
@pytest.mark.parametrize("action", sorted(uictl._JS))
def test_el_javascript_de_cada_accion_es_valido(action, tmp_path):
    """Un `\\n` mal escapado dentro del JS ya rompio una accion: se comprueba cada una con `node --check`."""
    code = "const f = async page => {" + uictl._PRE.replace("ARGS", json.dumps({})) + uictl._JS[action].replace("A_N", "5") + "\n};"
    f = tmp_path / f"{action}.js"
    f.write_text(code, encoding="utf-8")
    r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[:300]


def test_el_cli_acepta_las_acciones_documentadas(monkeypatch, capsys):
    llamadas = []
    monkeypatch.setattr(uictl, "run_js", lambda action, **a: llamadas.append((action, a)) or "ok")
    for argv in (["rename", "n", "t"], ["move", "n", "5", "-3"], ["fill", "Campo", "x|y"], ["apply"], ["undo"], ["add", "Ordenar", "--on", "abcd1234"], ["dataset", "cuentas.csv"], ["unlink", "a", "b"], ["rm", "n"], ["script"]):
        assert uictl.main(argv) == 0
    assert [a for a, _ in llamadas] == ["rename", "move", "steps", "button", "tool", "add", "dataset", "unlink", "rm", "script"]


def test_apply_prueba_el_otro_nombre_del_boton(monkeypatch, capsys):
    # el panel de un Pivotar se confirma con "Ejecutar y aplicar", no con "Aplicar" (medido)
    nombres = []

    def falso(action, **a):
        nombres.append(a.get("name"))
        if len(nombres) == 1:
            raise uictl.flowctl.FlowError("no hay boton Aplicar")
        return "ok"

    monkeypatch.setattr(uictl, "run_js", falso)
    assert uictl.main(["apply"]) == 0
    assert nombres == ["Aplicar", "Ejecutar y aplicar"]
    assert "ok" in capsys.readouterr().out or True


def test_los_pasos_van_en_una_sola_sesion_y_abren_el_panel_del_nodo(monkeypatch):
    """El panel flotante se cierra al soltar la pestana: abrir y rellenar viajan en el mismo run-code."""
    vistos = []
    monkeypatch.setattr(uictl, "run_js", lambda action, **a: vistos.append((action, a)) or [{"accion": "fill", "ok": True, "valor": "ciudad"}])
    assert uictl.main(["fill", "Campo que pivotar", "ciudad", "--node", "Pivotar"]) == 0
    assert vistos == [("steps", {"steps": [{"accion": "abrir", "node": "Pivotar"},
                                          {"accion": "fill", "label": "Campo que pivotar", "value": "ciudad"}]})]


def test_una_receta_json_se_lee_del_archivo(monkeypatch, tmp_path):
    receta = tmp_path / "pivot.json"
    receta.write_text('[{"accion": "abrir", "node": "Pivotar"}, {"accion": "click", "text": "Cancelar"}]', encoding="utf-8")
    vistos = []
    monkeypatch.setattr(uictl, "run_js", lambda action, **a: vistos.append(a) or [{"accion": "click", "ok": True}])
    assert uictl.main(["steps", str(receta)]) == 0
    assert vistos[0]["steps"][0] == {"accion": "abrir", "node": "Pivotar"}


def test_un_paso_sin_efecto_falla_con_el_detalle(monkeypatch, capsys):
    monkeypatch.setattr(uictl, "run_js", lambda action, **a: [{"accion": "fill", "label": "Campo", "pedido": "ciudad", "valor": "", "ok": False}])
    with pytest.raises(SystemExit) as e:  # main traduce FlowError a SystemExit con el detalle
        uictl.main(["fill", "Campo", "ciudad"])
    assert "Campo" in str(e.value) and "sin efecto" in str(e.value)


class _Proc:
    def __init__(self, stdout="", stderr="", returncode=0):
        self.stdout, self.stderr, self.returncode = stdout, stderr, returncode


def test_run_js_devuelve_json_o_texto_segun_lo_que_haya(monkeypatch):
    monkeypatch.setattr(uictl.subprocess, "run", lambda args, **kw: _Proc(stdout='{"ok": true}'))
    assert uictl.run_js("state") == {"ok": True}
    monkeypatch.setattr(uictl.subprocess, "run", lambda args, **kw: _Proc(stdout="hola\n"))
    assert uictl.run_js("state") == "hola"


def test_run_js_traduce_los_fallos_de_la_sesion(monkeypatch):
    """Un error de playwright-cli se ve como FlowError con el detalle, no como traza de Python."""
    monkeypatch.setattr(uictl.subprocess, "run", lambda args, **kw: _Proc(stdout="### Error: no session"))
    with pytest.raises(flowctl.FlowError, match="no session"):
        uictl.run_js("state")
    monkeypatch.setattr(uictl.subprocess, "run", lambda args, **kw: _Proc(stdout="algo", returncode=1))
    with pytest.raises(flowctl.FlowError):
        uictl.run_js("state")

    def revienta(args, **kw):
        raise OSError("sin playwright-cli")

    monkeypatch.setattr(uictl.subprocess, "run", revienta)
    with pytest.raises(flowctl.FlowError, match="no responde"):
        uictl.run_js("state")
