"""Reglas del validador `.dfw`: cada error tiene su caso, y el mensaje dice donde mirar.

`test_validate.py` comprueba los exports reales y los ejemplos sinteticos. Aqui se rompe un
flujo valido a proposito, una regla por prueba, porque un validador que no distingue el motivo
del fallo obliga a mirar el JSON a mano.
"""
import copy
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from emulator import dfw  # noqa: E402
import make_examples  # noqa: E402


def base() -> dict:
    """Un flujo que valida (fuente -> processor -> destino), para romperlo a gusto."""
    return copy.deepcopy(make_examples.s05_fork_union().dump())


def graph(d: dict) -> dict:
    return d["dataflow"]["graph"]


def nodo(d: dict, tipo: str) -> dict:
    """El primer nodo de ese tipo de nodo (`source`, `processor`, `target`)."""
    return next(n for n in graph(d)["nodes"] if n["type"] == tipo)


def errores(d: dict) -> str:
    return " | ".join(dfw.validate(d))


def test_el_flujo_base_valida():
    assert dfw.validate(base()) == []


def test_no_es_un_dfw():
    assert dfw.validate({"nada": 1}) == ["no es un .dfw (falta dataflow.graph)"]


def test_ids_de_nodo_duplicados():
    d = base()
    graph(d)["nodes"][1]["id"] = graph(d)["nodes"][0]["id"]
    assert "ids de nodo duplicados" in errores(d)


def test_sin_nodo_source_y_sin_nodo_target():
    d = base()
    graph(d)["nodes"] = [n for n in graph(d)["nodes"] if n["type"] == "processor"]
    graph(d)["edges"] = []
    assert "sin nodo source" in errores(d) and "sin nodo target" in errores(d)


def test_arista_con_handle_inexistente():
    d = base()
    graph(d)["edges"][0]["sourceHandle"] = "no-existe"
    assert "arista con handle inexistente" in errores(d)


def test_arista_con_direccion_invalida():
    d = base()
    e = graph(d)["edges"][0]
    e["sourceHandle"], e["targetHandle"] = e["targetHandle"], e["sourceHandle"]
    assert "arista con direccion invalida" in errores(d)


def test_handle_default_sin_conectar():
    d = base()
    graph(d)["edges"] = []
    assert "handle outgoing sin conectar" in errores(d)


def test_ciclo_en_el_grafo():
    d = base()
    aristas = graph(d)["edges"]
    ultimo = aristas[-1]
    primero = aristas[0]
    aristas.append({"id": "ciclo", "sourceHandle": ultimo["targetHandle"], "targetHandle": primero["sourceHandle"]})
    assert "el grafo tiene ciclos" in errores(d) or "direccion invalida" in errores(d)


def test_demasiados_script_processors():
    d = make_examples.s03_fork_union_script().dump()
    plantilla = next(n for n in graph(d)["nodes"] if n["component"]["type"] == "script")
    for i in range(dfw.MAX_SCRIPTS + 1):
        nuevo = copy.deepcopy(plantilla)
        nuevo["id"] = f"script-{i}"
        graph(d)["nodes"].append(nuevo)
    assert "script processors (max" in errores(d)


def test_source_invalido():
    d = base()
    src = nodo(d, "source")
    src["component"]["type"] = "otraCosa"
    assert "source invalido" in errores(d)


def test_source_sin_entity_id():
    d = base()
    del nodo(d, "source")["component"]["properties"]["dataEntity"]
    assert "sin dataEntity.entityId" in errores(d)


def test_source_con_entity_id_que_no_esta_en_sources():
    d = base()
    nodo(d, "source")["component"]["properties"]["dataEntity"]["entityId"] = "no-esta"
    assert "no esta en 'sources'" in errores(d)


def test_linked_source_y_noop_target_son_entradas_de_subflow():
    """Un subflow empieza en `linkedSource` y termina en `noOpTarget`: no se validan igual."""
    errs = dfw.validate_graph({"nodes": [{"id": "x", "type": "source", "label": "l",
                                         "component": {"type": "linkedSource", "properties": {}},
                                         "handles": {}},
                                        {"id": "y", "type": "target", "label": "t",
                                         "component": {"type": "noOpTarget", "properties": {}},
                                         "handles": {}}]}, "subflow 1")
    assert [e for e in errs if "invalido" in e or "vacio" in e] == []


def test_target_sin_settings_completos():
    d = base()
    tgt = nodo(d, "target")
    tgt["component"]["properties"]["configuration"]["settings"].pop("format")
    assert "settings.format vacio" in errores(d)


def test_processor_desconocido():
    d = base()
    proc = next(n for n in graph(d)["nodes"] if n["type"] == "processor")
    proc["component"]["type"] = "inventado"
    assert "processor desconocido" in errores(d)


def test_processor_sin_su_clave_obligatoria():
    d = base()
    proc = next(n for n in graph(d)["nodes"] if n["component"]["type"] == "union")
    proc["component"]["properties"]["configuration"].pop("unionAll")
    assert "falta configuration.unionAll" in errores(d)


def test_typed_con_type_desconocido_y_con_su_configuracion_ausente():
    f = make_examples.s01_db_a_s3().dump()
    # `data-cleansing` necesita su objeto de configuracion segun el tipo
    flujo = _con_processor(f, "data-cleansing", {"type": "REPLACE_WITH_VALUE"})
    assert "falta replaceWithValueConfiguration" in errores(flujo)
    flujo = _con_processor(f, "data-cleansing", {"type": "NO_EXISTE"})
    assert "type 'NO_EXISTE' desconocido" in errores(flujo)


def test_join_sin_funcion_valida_ni_condiciones():
    roto = _con_processor(make_examples.s01_db_a_s3().dump(), "join", {"joinFunction": "NO", "conditions": []})
    salida = errores(roto)
    assert "joinFunction invalido" in salida and "join sin condiciones" in salida


def test_filter_con_operador_logico_y_sin_filtros():
    d = _con_processor(make_examples.s01_db_a_s3().dump(), "filter", {"logicalOpType": "NO", "filters": []})
    salida = errores(d)
    assert "logicalOpType invalido" in salida and "sin filtros" in salida


def test_aggregate_sin_operaciones():
    d = _con_processor(make_examples.s01_db_a_s3().dump(), "aggregate", {"groupBy": [], "operations": []})
    assert "aggregate sin operaciones" in errores(d)


def test_field_selector_sin_campos_seleccionados():
    d = _con_processor(make_examples.s01_db_a_s3().dump(), "field-selector",
                       {"selectors": [{"selected": False}]})
    assert "field-selector sin campos seleccionados" in errores(d)


def test_union_con_una_sola_entrada():
    d = base()
    union = next(n for n in graph(d)["nodes"] if n["component"]["type"] == "union")
    union["handles"]["incoming"] = union["handles"]["incoming"][:1]
    assert "union necesita >=2 entradas" in errores(d)


def test_subflow_con_referencia_rota():
    d = make_examples.s04_subflow().dump()
    d["subflows"][0]["graph"]["nodes"] = []
    salida = errores(d)
    assert "subflow" in salida


def _con_processor(d: dict, ctype: str, cfg: dict) -> dict:
    """Cambia el processor del medio por `ctype` con `cfg`, y deja el flujo conectado."""
    proc = next(n for n in graph(d)["nodes"] if n["type"] == "processor")
    proc["component"]["type"] = ctype
    proc["component"]["properties"]["configuration"] = cfg
    proc["component"].setdefault("properties", {})["configuration"] = cfg
    return d
