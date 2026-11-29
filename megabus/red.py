"""
Construye la red de transporte a partir de lo que DEDUCE el motor lógico.

El código de búsqueda nunca lee el archivo .kb directamente: le pregunta a la
base de conocimiento (consultas lógicas) qué conexiones están activas, cuánto
cuesta cada transbordo, etc. Así, si cambia una regla, cambia el
comportamiento del sistema sin reescribir el algoritmo.
"""

from __future__ import annotations

import difflib
import math
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .motor_logico import BaseConocimiento

RUTA_KB = Path(__file__).parent / "conocimiento" / "megabus.kb"


@dataclass(frozen=True)
class Estacion:
    id: str
    nombre: str
    lat: float
    lon: float
    tipo: str


@dataclass(frozen=True)
class Arco:
    destino: str
    linea: str
    minutos: int


def normalizar(texto: str) -> str:
    """Minúsculas y sin tildes: 'Batallón' -> 'batallon'."""
    texto = unicodedata.normalize("NFD", texto.strip().lower())
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return texto.replace("_", " ")


def distancia_km(a: Estacion, b: Estacion) -> float:
    """Distancia en línea recta (fórmula de Haversine)."""
    r = 6371.0
    la1, lo1, la2, lo2 = map(math.radians, (a.lat, a.lon, b.lat, b.lon))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


class RedTransporte:
    def __init__(self, cerradas: list[str] | None = None, ruta_kb: Path = RUTA_KB):
        self.kb = BaseConocimiento()
        self.kb.cargar_archivo(ruta_kb)
        self.hechos_base = self.kb.total_hechos()

        self.estaciones: dict[str, Estacion] = {}
        tipos = {f["E"]: f["T"] for f in self.kb.consultar("tipo(E, T)")}
        for f in self.kb.consultar("estacion(E, N, La, Lo)"):
            self.estaciones[f["E"]] = Estacion(f["E"], str(f["N"]), f["La"], f["Lo"], tipos.get(f["E"], "sencilla"))

        # Hechos dinámicos: estaciones cerradas (obras, eventos, emergencias)
        self.cerradas = [self.resolver_estacion(c) for c in (cerradas or [])]
        for c in self.cerradas:
            self.kb.agregar_hecho("cerrada", (c,))

        self.hechos_deducidos = self.kb.inferir()

        self.lineas = {f["L"]: str(f["N"]) for f in self.kb.consultar("linea(L, N)")}
        self.adyacencia: dict[str, list[Arco]] = {e: [] for e in self.estaciones}
        for f in self.kb.consultar("conexion_activa(L, A, B, T)"):
            self.adyacencia[f["A"]].append(Arco(f["B"], f["L"], f["T"]))
        for arcos in self.adyacencia.values():
            arcos.sort(key=lambda a: (a.linea, a.destino))

        self.costo_transbordo: dict[tuple[str, str, str], int] = {
            (f["E"], f["A"], f["B"]): f["C"] for f in self.kb.consultar("costo_transbordo(E, A, B, C)")
        }

    # --- utilidades ------------------------------------------------------------
    def nombre(self, id_estacion: str) -> str:
        return self.estaciones[id_estacion].nombre

    def resolver_estacion(self, texto: str) -> str:
        """Acepta id o nombre (con o sin tildes, parcial). Lanza ValueError si no existe."""
        buscado = normalizar(texto)
        por_clave = {normalizar(e.id): e.id for e in self.estaciones.values()}
        por_nombre = {normalizar(e.nombre): e.id for e in self.estaciones.values()}
        for tabla in (por_clave, por_nombre):
            if buscado in tabla:
                return tabla[buscado]
        parciales = sorted({i for n, i in por_nombre.items() if buscado in n})
        if len(parciales) == 1:
            return parciales[0]
        if len(parciales) > 1:
            opciones = ", ".join(self.nombre(p) for p in parciales)
            raise ValueError(f"'{texto}' es ambiguo. ¿Quiso decir: {opciones}?")
        todos = {**por_nombre, **por_clave}
        sugerencias = difflib.get_close_matches(buscado, list(todos), n=5, cutoff=0.6)
        ids = list(dict.fromkeys(todos[s] for s in sugerencias))[:3]
        extra = f" ¿Quiso decir: {', '.join(self.nombre(i) for i in ids)}?" if ids else ""
        raise ValueError(f"No existe la estación '{texto}'.{extra}")

    def disponible(self, id_estacion: str) -> bool:
        return self.kb.es_verdad(f"disponible({id_estacion})")

    def lineas_de(self, id_estacion: str) -> list[str]:
        return sorted(f["L"] for f in self.kb.consultar(f"sirve(L, {id_estacion})"))
