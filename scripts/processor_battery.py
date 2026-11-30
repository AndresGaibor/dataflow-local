"""Bateria de processors: cada caso es `clientes` -> un processor -> destino, ejecutado en el emulador y en el tenant.

Cada caso es un processor suelto, un join o una cadena de 3 a 4 pasos; compara contenido y las 8 primeras filas (orden y formato). Para cada caso: arma el grafo con `emulator.builder`, lo sube a un clon descartable `emu_v_*` del flujo base
(reutilizando su fuente `clientes`), toma el script que genera Qlik, lo ejecuta en una app `emu_oracle_*` y
compara las huellas con las del emulador. Todo lo que crea lo borra al terminar.

Requisitos: `dfemu setup` hecho; `DFEMU_BASE_APP` debe ser un flujo cuya fuente sea `clientes.csv` (de `data/practica`).
Uso: python scripts/processor_battery.py [caso ...]      (sin argumentos, todos; escribe en el tenant)
Los casos estan en processor_battery_cases.json. `calculate-fields` no se prueba: un PUT no puede provocar la
evaluacion de la expresion y el servidor responde POTENTIAL_STALE_EXPRESSION.
"""
import copy
import json
import os
import sys
import traceback
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from emulator import bridge, compare, oracle, runner  # noqa: E402
from emulator.builder import Flow, flt, sel  # noqa: E402
from emulator.remote import BASE_APP_ID, Remote  # noqa: E402

CLIENTES = ["cliente_id", "cedula", "nombre", "apellido", "fecha_nacimiento", "ciudad", "provincia", "region",
            "email", "telefono", "segmento", "fecha_registro"]
HEAD = 8  # primeras filas que se comparan como texto (orden y formato de lo escrito)
# columnas cuyos valores no pueden coincidir: HASH_DATA se emula con md5 y Qlik usa otro algoritmo
# joins: el orden de salida de Qlik no es reproducible (se comparan por contenido), "*" salta todas las columnas
NO_HEAD = {"hash": {"email"}, "cadena_concat_hash_quitar": {"nombre_completo"},
           **{n: {"*"} for n in ("join_inner", "join_left", "join_full", "join_full_disjunto", "join_right_disjunto",
                                 "join_left_orden", "join_full_orden", "join_clave_ciudad")}}
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "processor_battery_cases.json"), encoding="utf-8") as fh:
    CASES = json.load(fh)


def base_entity(remote: Remote) -> str:
    """id de la fuente del flujo base (el `entityId` es propio de cada flujo, ver 9 ter)."""
    df = remote._get(f"v1/dataflows/{remote.dataflow_id(BASE_APP_ID)}")
    for n in df["graph"]["nodes"]:
        if n["component"]["type"] == "analyticsSource":
            return str(n["component"]["properties"]["dataEntity"]["entityId"])
    raise SystemExit("el flujo base no tiene una fuente")


def build(name: str, entity: str):
    ctype, cfg = CASES[name]
    f = Flow(f"emu_p_{name}")
    src = f.dataset("clientes", "clientes.csv", CLIENTES)
    tgt = f.target("Destino", f"emu_p_{name}", x=920)
    if ctype in ("join", "joinchain"):
        # autounion: fork -> rama completa (izquierda) + rama filtrada con solo cliente_id y ciudad como ciudad_ref (derecha)
        jcfg, after = (cfg, []) if ctype == "join" else (cfg["join"], cfg["after"])
        left_city = None if ctype == "join" else cfg.get("left_city")  # rama izquierda filtrada: ramas disjuntas (filas solo a la derecha)
        fk, jn = f.proc("fork", "Fork", {}, x=260), f.proc("join", name, jcfg, x=700)
        right = {} if ctype == "join" else cfg.get("right", {})  # rama derecha a medida (por omision: Quito, cliente_id y ciudad_ref)
        quito = f.proc("filter", "Rama derecha", flt(*[("ciudad", "EQUAL", c) for c in right.get("cities", ["Quito"])], op="ANY"), x=420)
        ref = f.proc("field-selector", "Referencia", sel(*[c if isinstance(c, str) else tuple(c) for c in
                                                         right.get("select", ["cliente_id", ["ciudad", "ciudad_ref"]])]), x=560)
        f.link(src, fk)
        left = []  # pasos de la rama izquierda antes del join
        if left_city:
            left.append(f.proc("filter", f"Solo {left_city}", flt(("ciudad", "EQUAL", left_city)), x=420))
        if ctype == "joinchain" and cfg.get("left_sort_desc"):  # distingue "orden de la izquierda" de "orden por clave"
            left.append(f.proc("sort", "Izquierda desc", {"sortFields": [{"fieldPath": "cedula", "sortOrder": "DESCENDING"}]}, x=500))
        f.chain(fk, *left, jn) if left else f.link(fk, jn)
        f.link(fk, quito, out="OPTIONAL_1")
        f.chain(quito, ref, jn)
        f.chain(jn, *[f.proc(t, f"{name}_{i}", c, x=800 + 120 * i) for i, (t, c) in enumerate(after)], tgt)
    elif ctype == "chain":  # pasos lineales: cada uno es [tipo, configuracion]
        f.chain(src, *[f.proc(t, f"{name}_{i}", c, x=300 + 140 * i) for i, (t, c) in enumerate(cfg)], tgt)
    elif ctype == "forkunion":  # fork en dos filtros que se unen y se ordenan
        fk = f.proc("fork", "Fork", {}, x=260)
        a, b = (f.proc("filter", c, flt(("ciudad", "EQUAL", c)), x=460) for c in ("Quito", "Guayaquil"))
        un = f.proc("union", "Union", {"unionAll": True}, x=700)
        f.link(src, fk)
        f.link(fk, a)
        f.link(fk, b, out="OPTIONAL_1")
        f.link(a, un)
        f.link(b, un)
        f.chain(un, f.proc("sort", "Orden", {"sortFields": [{"fieldPath": "cedula", "sortOrder": "ASCENDING"}]}, x=820), tgt)
    else:
        f.chain(src, f.proc(ctype, name, cfg, x=380), tgt)
    dump = f.dump()
    graph = copy.deepcopy(dump["dataflow"]["graph"])
    for n in graph["nodes"]:
        if n["component"]["type"] == "analyticsSource":
            n["component"]["properties"]["dataEntity"]["entityId"] = entity
    return dump, graph


def run_case(name: str, b: bridge.Bridge, r: Remote, entity: str, data: str, out: str) -> tuple[str, str]:
    dump, graph = build(name, entity)
    try:
        local = compare.local_fingerprints([t["dest"] for t in runner.run(dump, data, os.path.join(out, name))], head=HEAD)
    except Exception as e:  # noqa: BLE001
        return "EMULADOR", f"{type(e).__name__}: {str(e)[:150]}"
    clone = r.clone(BASE_APP_ID, "emu_v_" + uuid.uuid4().hex[:8])
    try:
        res = r.push_graph(clone, graph)
    finally:
        r.discard(clone.app_id)
    if res.validity.get("status") != "VALID" or not res.script:
        codes = [v.get("code") for v in res.validity.get("nodesConstraintViolations") or []]
        return "SERVIDOR " + str(res.validity.get("status")), str(codes)
    try:
        remote = oracle.run_script(b, res.script, uuid.uuid4().hex[:8], head=HEAD)
    except Exception as e:  # noqa: BLE001
        return "TENANT", f"{type(e).__name__}: {str(e)[:200]}"
    diffs = compare.compare(local, remote, skip_head=NO_HEAD.get(name, frozenset()))
    return ("OK" if not diffs else "DIFERENCIAS"), "; ".join(diffs)[:400]


def main(names: list[str]) -> int:
    for n in names:
        if n not in CASES:
            raise SystemExit(f"caso desconocido: {n}. Casos: {', '.join(CASES)}")
    b = bridge.Bridge(apply=True)
    r = Remote(b)
    entity = base_entity(r)
    bad = 0
    for name in names or list(CASES):
        try:
            status, detail = run_case(name, b, r, entity, os.path.join(ROOT, "data", "practica"), os.path.join(ROOT, "out", "battery"))
        except Exception:  # noqa: BLE001
            status, detail = "ERROR", traceback.format_exc().splitlines()[-1][:200]
        bad += status != "OK"
        print(f"{name:14} {status:18} {detail}", flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    from emulator.console import utf8_stdout

    utf8_stdout()
    sys.exit(main(sys.argv[1:]))
