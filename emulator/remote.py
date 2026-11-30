"""Lectura de flujos del tenant (solo GET, a través de Bridge)."""
import copy
import json
import os
import sys
import uuid
from typing import Any, NamedTuple

from .bridge import PREFIX, SANDBOX_SPACE_ID, Bridge, BridgeError, SafetyError, _is_emu, valid_id

# Flujo base que solo se lee y se clona; se configura con DFEMU_BASE_APP.
BASE_APP_ID = os.environ.get("DFEMU_BASE_APP", "00000000-0000-0000-0000-000000000001")
LIST_LIMIT = 100  # tope de `v1/items`; por encima de él el listado puede estar truncado


class FlowRef(NamedTuple):
    name: str
    app_id: str
    space_id: str


class UnsupportedGraph(Exception):
    pass


class Clone(NamedTuple):
    app_id: str
    dataflow_id: str
    name: str


class PushResult(NamedTuple):
    validity: dict
    script: str


REJECT_CODE = "DATAFLOW_STRUCTURAL_ERROR"  # el servidor rechaza el PUT con error HTTP, sin validity
STALE_EXPRESSION = "POTENTIAL_STALE_EXPRESSION"  # nodo calculate-fields nuevo: se limpia repitiendo el PUT
MAX_STALE_PUTS = 6  # un PUT por cada nivel de expresiones encadenadas, con tope


def _rejection_label(stderr: str) -> str:
    """detail (o title) del primer error del JSON que sigue a 'Error:'; si no se lee, el inicio de stderr."""
    try:
        body, _ = json.JSONDecoder().raw_decode(stderr, stderr.index("{"))
        err = body["errors"][0]
        return err.get("detail") or err.get("title") or stderr[:200]
    except (ValueError, KeyError, IndexError, TypeError):
        return stderr[:200]


def _is_subflow(node: dict) -> bool:
    return (node.get("component") or {}).get("type") == "subflow"


def _check(x: object) -> str:
    """Id del tenant ya validado; si la respuesta no lo trae, error claro en vez de un id vacio."""
    if not isinstance(x, str) or not valid_id(x):
        raise SafetyError(f"id inválido: {x!r}")
    return x


class Remote:
    def __init__(self, bridge: Bridge):
        self._b = bridge

    def _get(self, path: str, key: str | None = None) -> Any:
        v = self._b.get(path)
        if not isinstance(v, dict) or (key is not None and key not in v):
            raise BridgeError(f"respuesta sin datos válidos de {path}")
        return v[key] if key is not None else v

    def _get_str(self, path: str, key: str) -> str:
        """Un campo de texto obligatorio de la respuesta: si el servidor manda otra cosa, se dice."""
        valor = self._get(path, key)
        if not isinstance(valor, str):
            raise BridgeError(f"respuesta inesperada de {path}: `{key}` no es texto")
        return valor

    def list_dataflows(self, space_id: str | None = None) -> list[FlowRef]:
        resp = self._b.get("v1/items", {"resourceType": "app", "limit": LIST_LIMIT})
        items = (resp.get("data") or []) if isinstance(resp, dict) else (resp or [])
        if len(items) >= LIST_LIMIT:
            print(f"posible listado truncado: {len(items)} items", file=sys.stderr)
        refs = []
        for it in items:
            app_id = (it.get("resourceAttributes") or {}).get("id") or it.get("resourceId")
            if it.get("resourceSubType") != "dataflow-prep" or not app_id:
                continue
            refs.append(FlowRef(it.get("name") or "", app_id, it.get("spaceId") or ""))
        return [r for r in refs if space_id is None or r.space_id == space_id]

    def find(self, name: str) -> FlowRef:
        """Busca un flujo por nombre exacto sin depender del listado general.

        `v1/items` se trunca (el tenant tiene mas de 100 apps), asi que primero se filtra por `name`,
        que es lo que hace la propia interfaz, y solo si no aparece se recorre el listado.
        """
        resp = self._b.get("v1/items", {"resourceType": "app", "limit": 20, "name": name})
        items = (resp.get("data") or []) if isinstance(resp, dict) else (resp or [])
        for it in items:
            if it.get("name") != name or it.get("resourceSubType") != "dataflow-prep":
                continue
            app_id = (it.get("resourceAttributes") or {}).get("id") or it.get("resourceId")
            if app_id:
                return FlowRef(name, app_id, it.get("spaceId") or "")
        for ref in self.list_dataflows():
            if ref.name == name:
                return ref
        raise BridgeError(f"no existe un flujo `{name}`")

    def dataflow_id(self, app_id: str) -> str:
        return self._get_str(f"v1/dataflow-apps/{_check(app_id)}", "dataflowId")

    # --- fuentes (medido 2026-11-28 con la interfaz y reproducido por API) ---------------------
    def dataset(self, name: str) -> dict:
        """Item del catalogo por nombre (o sin la extension): de ahi salen `datasetId` y `qri`."""
        pedido = name[:-4] if name.lower().endswith(".csv") else name
        for candidato in (f"{pedido}.csv", pedido):
            resp = self._b.get("v1/items", {"resourceType": "dataset", "limit": 20, "name": candidato})
            items = (resp.get("data") or []) if isinstance(resp, dict) else (resp or [])
            for it in items:
                if isinstance(it, dict) and it.get("name", "").lower() in (candidato.lower(), f"{pedido.lower()}.csv"):
                    return it
        raise BridgeError(f"no hay un dataset `{name}` en el catalogo")

    def _connections(self, app_id: str, store_type: str = "", space: str = "") -> dict:
        """Bloque `connections` de una fuente ya registrada: lo pone el conector del espacio, no se inventa.

        Se busca primero en el propio flujo y, si aun no tiene fuentes, en cualquier otro legible del
        espacio (el conector es del espacio, no del flujo).
        """
        candidatos = [app_id] + [ref.app_id for ref in self.list_dataflows()]
        for app in dict.fromkeys(candidatos):
            try:
                ds = self._get(f"v1/dataflow-apps/{_check(app)}/datasources")
            except BridgeError:
                continue
            for s in ds.get("sources") or []:
                for conns in (s.get("connections") or {}).values():
                    if not isinstance(conns, dict) or not conns.get("dataconnectorPrefix"):
                        continue
                    mismo_tipo = not store_type or conns.get("typeName") == store_type
                    mismo_espacio = not space or conns.get("space") == space
                    if mismo_tipo and mismo_espacio:
                        return {conns.get("name", "DataFiles"): conns}
        raise BridgeError("no hay ninguna fuente legible de la que copiar el conector del espacio; "
                          "registra una a mano en algun flujo emu_")

    def _local_fields(self, name: str) -> list:
        """Columnas del CSV local con el mismo nombre: la API no expone las del catalogo.

        Shortcut: solo sirve para los datasets de `data/practica`. Para otro, pasa `fields` a mano.
        """
        ruta = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "practica", name)
        try:
            with open(ruta, encoding="utf-8-sig") as f:
                cabecera = f.readline().strip()
        except OSError:
            return []
        return [c.strip().strip('"') for c in cabecera.split(",") if c.strip()]

    def add_source(self, app_id: str, dataset: str, fields: list | None = None) -> dict:
        """Registra un dataset del espacio como fuente del flujo y devuelve su `sourceId`.

        El cuerpo lo manda la interfaz al pulsar «Cargar en el flujo de datos»: `{"datasources": [...]}`
        con `datasetId`, `qri`, el conector y la tabla; los `fields` los resuelve el servidor (`[]` vale).
        """
        it = self.dataset(dataset)
        attrs = it.get("resourceAttributes") or {}
        conns = self._connections(app_id, attrs.get("dataStoreType", ""), it.get("spaceId") or "")
        tabla = (it.get("name") or "").rsplit(".", 1)[0]
        prefijo = next(iter(conns.values())).get("dataconnectorPrefix", "") if conns else ""
        columnas = fields or self._local_fields(it.get("name") or "")
        if not columnas:
            raise BridgeError(f"no se que columnas tiene '{dataset}'; pasalas a mano (`fields`) — la API no "
                              "publica el esquema del catalogo")
        # La CLAVE del conector lleva el prefijo del espacio ("Entrenamiento Dataflow:DataFiles"): el script
        # que genera el servidor escribe `lib://<clave>/...`, y con la clave corta el motor no encuentra la
        # conexion al recargar (medido: `lib://DataFiles/...` -> recarga FAILED en la seccion generada)
        clave = f"{prefijo}{next(iter(conns))}"
        conns = {clave: next(iter(conns.values()))}
        cuerpo = {"datasources": [{
            "connections": conns,
            # el nombre lleva el prefijo del conector: el script generado usa `lib://<nombre>/...` y sin el
            # prefijo el motor no encuentra la conexion al recargar (medido: falla en la seccion generada)
            "tables": [{"databaseName": it.get("name"), "dataconnectorName": clave,
                        "dataconnectorPrefix": prefijo, "fields": [{"name": c} for c in columnas],
                        "tableName": tabla, "tableAlias": tabla,
                        "formatSpec": "(txt, utf8, embedded labels, delimiter is ',', msq)", "ownerName": "TYPE9_CSV"}],
            "qri": attrs.get("secureQri") or attrs.get("qri"), "datasetId": it.get("resourceId")}]}
        res = self._b.post(f"v1/dataflow-apps/{_check(app_id)}/datasources", cuerpo) or {}
        source_id = res.get("id") or next((s.get("sourceId") for s in
                                           (self._get(f"v1/dataflow-apps/{_check(app_id)}/datasources").get("sources") or [])
                                           if s.get("datasetId") == it.get("resourceId")), None)
        if not source_id:
            raise BridgeError("el servidor aceptó la fuente pero no devolvió su id")
        return {"sourceId": source_id, "datasetId": it.get("resourceId"), "name": it.get("name"),
                "table": tabla, "fields": columnas}


    def script_of(self, app_id: str) -> str:
        return self._get_str(f"v1/apps/{_check(app_id)}/scripts/current", "script")

    def clone(self, base_app_id: str, name: str) -> Clone:
        resp = self._b.post(f"v1/dataflow-apps/{_check(base_app_id)}/actions/copy",
                            {"name": name, "usage": "DATAFLOW_PREP", "spaceId": SANDBOX_SPACE_ID})
        if not isinstance(resp, dict) or "id" not in resp or "dataflowId" not in resp:
            raise BridgeError("respuesta sin datos válidos de la copia")
        return Clone(_check(resp["id"]), _check(resp["dataflowId"]), name)

    def create(self, name: str) -> Clone:
        """Flujo nuevo y vacio (no es una copia): la app nace con su dataflow y sin nodos."""
        if not _is_emu({"name": name, "spaceId": SANDBOX_SPACE_ID}):
            raise SafetyError(f"'{name}' no es un nombre emu_ para crear un flujo")
        resp = self._b.post("v1/dataflow-apps", {"name": name, "usage": "DATAFLOW_PREP",
                                                 "spaceId": SANDBOX_SPACE_ID})
        if not isinstance(resp, dict) or "dataflowId" not in resp:
            raise BridgeError("respuesta sin dataflowId al crear el flujo")
        app_id = ((resp.get("details") or {}).get("attributes") or {}).get("id") or resp.get("id")
        return Clone(_check(app_id), _check(resp["dataflowId"]), name)

    def target_template(self, base_app_id: str) -> dict:
        """Configuracion del destino de otro flujo, para no inventar el conector de salida.

        Shortcut: el destino de un flujo nuevo se clona del base (conector, formato y espacio); lo unico
        que se cambia es el nombre del archivo.
        """
        for n in self._get(f"v1/dataflows/{_check(self.dataflow_id(base_app_id))}").get("graph", {}).get("nodes", []):
            comp = n.get("component") or {}
            if comp.get("type") == "analyticsTarget":
                return copy.deepcopy((comp.get("properties") or {}).get("configuration") or {})
        raise BridgeError(f"`{base_app_id}` no tiene destino del que copiar la plantilla")

    def push_graph(self, clone: Clone, graph: dict) -> PushResult:
        for attempt in range(1, MAX_STALE_PUTS + 1):
            df = self._get(f"v1/dataflows/{_check(clone.dataflow_id)}")
            body = {k: v for k, v in df.items() if k != "validity"}
            body["graph"] = graph
            try:
                resp = self._b.put(f"v1/dataflows/{clone.dataflow_id}", body)
            except BridgeError as e:
                if REJECT_CODE not in (e.stderr or ""):
                    raise
                return PushResult({"status": "REJECTED", "label": _rejection_label(e.stderr),
                                   "nodesConstraintViolations": []}, "")
            if not isinstance(resp, dict) or "validity" not in resp:
                raise BridgeError("respuesta del PUT sin validity")
            codes = {v.get("code") for v in resp["validity"].get("nodesConstraintViolations") or []}
            # un nodo calculate-fields nuevo sale INVALID con POTENTIAL_STALE_EXPRESSION y un PUT identico lo limpia
            # (medido): el servidor evalua las expresiones al ver el nodo. Con calculate-fields encadenados cada PUT
            # evalua un nivel mas (dos niveles: INVALID, INVALID, VALID), asi que se repite mientras solo queden esas
            if attempt < MAX_STALE_PUTS and codes == {STALE_EXPRESSION}:
                continue
            break
        return PushResult(resp["validity"], self.script_of(clone.app_id))

    def discard(self, app_id: str) -> None:
        self._b.delete(f"v1/apps/{_check(app_id)}")

    def _datafiles_conn_id(self) -> str:
        conns = self._b.get("v1/data-connections", {"spaceId": SANDBOX_SPACE_ID, "limit": 50})
        if not isinstance(conns, list):
            raise BridgeError("respuesta sin datos válidos de conexiones")
        datafiles = [c for c in conns if (c.get("qName") or c.get("name")) == "DataFiles"]
        if not datafiles:
            raise BridgeError("no se encontró la conexión DataFiles")
        return _check(datafiles[0]["id"])

    def list_emu(self) -> tuple[list[FlowRef], list[str]]:
        """Apps y archivos `emu_*` del espacio permitido; nada de otros espacios.

        No usa `list_dataflows`: tambien hay que borrar apps `emu_*` que no son de flujo.
        """
        resp = self._b.get("v1/items", {"resourceType": "app", "limit": LIST_LIMIT})
        items = (resp.get("data") or []) if isinstance(resp, dict) else (resp or [])
        if len(items) >= LIST_LIMIT:
            print(f"posible listado truncado: {len(items)} items", file=sys.stderr)
        flows = []
        for it in items:
            app_id = (it.get("resourceAttributes") or {}).get("id") or it.get("resourceId")
            if app_id and it.get("spaceId") == SANDBOX_SPACE_ID and str(it.get("name", "")).startswith(PREFIX):
                flows.append(FlowRef(it.get("name") or "", app_id, it["spaceId"]))
        found = self._b.get("v1/data-files", {"connectionId": self._datafiles_conn_id(), "limit": 100}) or []
        files = sorted({f["name"] for f in found if str(f.get("name", "")).startswith(PREFIX)})
        return flows, files

    def discard_files(self, names: list[str]) -> None:
        if not names:
            return
        conn_id = self._datafiles_conn_id()
        ids = []
        for name in names:
            found = self._b.get("v1/data-files", {"connectionId": conn_id, "name": name}) or []
            ids += [f["id"] for f in found if f.get("name") == name]  # coincidencia exacta
        if ids:
            self._b.post("v1/data-files/actions/delete", {"delete": [{"id": i} for i in ids]})

    def validity_of(self, graph: dict, base_app_id: str = BASE_APP_ID) -> PushResult:
        clone = self.clone(base_app_id, "emu_v_" + uuid.uuid4().hex[:8])
        try:
            return self.push_graph(clone, self._with_clone_subflows(clone, graph))
        finally:
            try:
                self.discard(clone.app_id)
            except (BridgeError, SafetyError) as e:  # no ocultar el error original
                print(f"aviso: no se pudo descartar el clon {clone.app_id}: {e}", file=sys.stderr)

    def _with_clone_subflows(self, clone: Clone, graph: dict) -> dict:
        """Apunta cada nodo subflow al subflow que el clon tiene como propio.

        Clonar un flujo copia sus subflows con ids nuevos; subir un grafo que apunta a los subflows
        del original daña el clon (SUBFLOW_CREATION_ERROR). El nodo se empareja por su id, que se
        conserva en la copia. Un subflow que el flujo base no tiene no se puede crear: se rechaza.
        """
        nodes = [n for n in graph.get("nodes", []) if isinstance(n, dict) and _is_subflow(n)]
        if not nodes:
            return graph
        own = {n["id"]: ((n["component"].get("properties") or {}).get("configuration") or {}).get("dataflowId")
               for n in self._get(f"v1/dataflows/{_check(clone.dataflow_id)}")["graph"]["nodes"] if _is_subflow(n)}
        for n in nodes:
            if not own.get(n.get("id")):  # el base no lo tiene, o su subflow no trae dataflowId
                raise UnsupportedGraph(f"el flujo base no tiene el subflow del nodo {n.get('id')}; "
                                       "use --base-app con el flujo del que viene el grafo")
        graph = copy.deepcopy(graph)
        for n in graph["nodes"]:
            if _is_subflow(n):
                cfg = n["component"].setdefault("properties", {}).setdefault("configuration", {})
                cfg["dataflowId"] = own[n["id"]]
        return graph

    def pull(self, app_id: str) -> dict:
        df_id = _check(self.dataflow_id(app_id))
        return {
            "appId": app_id,
            "dataflowId": df_id,
            "dataflow": self._get(f"v1/dataflows/{df_id}"),
            "script": self.script_of(app_id),
        }
