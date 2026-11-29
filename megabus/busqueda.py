"""
Estrategias de búsqueda sobre el espacio de estados de la red Megabús.

ESTADO = (estación actual, línea en la que se viaja).
Se incluye la línea en el estado porque cambiar de línea (transbordo) tiene un
costo; dos personas en la misma estación pero en líneas distintas no están en
la misma situación.

Algoritmos implementados:
  - Amplitud (BFS) ............ no informada; minimiza número de paradas.
  - Costo uniforme (Dijkstra) . no informada; minimiza el costo acumulado g(n).
  - Voraz (primero el mejor) .. informada; usa solo h(n). Rápida, no óptima.
  - A* ........................ informada; usa f(n) = g(n) + h(n). Óptima si
                                h es admisible (no sobreestima).

Heurística h(n): distancia en línea recta (Haversine) hasta el destino,
dividida por la velocidad MÁXIMA observada en la red (V_MAX, calculada a partir
de los tramos de la base de conocimiento). Como ningún tramo se recorre más
rápido que V_MAX y la línea recta es la distancia más corta posible, h nunca
sobreestima el tiempo real => es ADMISIBLE (y además consistente).
"""

from __future__ import annotations

import heapq
import itertools
import time
from collections import deque
from dataclasses import dataclass, field

from .red import RedTransporte, distancia_km

PESO_TRANSBORDO = 1000    # criterio "transbordos": un transbordo pesa más que cualquier tiempo

CRITERIOS = ("tiempo", "transbordos", "paradas")
ALGORITMOS = ("astar", "ucs", "voraz", "bfs")
NOMBRES_ALGORITMO = {
    "astar": "A* (A estrella)",
    "ucs": "Costo uniforme (Dijkstra)",
    "voraz": "Voraz primero el mejor",
    "bfs": "Búsqueda en amplitud (BFS)",
}


@dataclass
class Paso:
    desde: str
    hasta: str
    linea: str
    minutos: int
    transbordo_min: int = 0   # espera por transbordo ANTES de este tramo


@dataclass
class Resultado:
    algoritmo: str
    criterio: str
    origen: str
    destino: str
    encontrado: bool
    pasos: list[Paso] = field(default_factory=list)
    nodos_expandidos: int = 0
    nodos_generados: int = 0
    milisegundos: float = 0.0

    @property
    def tiempo_viaje(self) -> int:
        return sum(p.minutos for p in self.pasos)

    @property
    def tiempo_transbordos(self) -> int:
        return sum(p.transbordo_min for p in self.pasos)

    @property
    def tiempo_total(self) -> int:
        return self.tiempo_viaje + self.tiempo_transbordos

    @property
    def transbordos(self) -> int:
        return sum(1 for p in self.pasos if p.transbordo_min > 0)

    @property
    def paradas(self) -> int:
        return len(self.pasos)

    def tramos_por_linea(self) -> list[tuple[str, list[str], int]]:
        """Agrupa los pasos en segmentos continuos sobre la misma línea."""
        grupos: list[tuple[str, list[str], int]] = []
        for p in self.pasos:
            if grupos and grupos[-1][0] == p.linea and p.transbordo_min == 0:
                linea, estaciones, minutos = grupos[-1]
                grupos[-1] = (linea, estaciones + [p.hasta], minutos + p.minutos)
            else:
                grupos.append((p.linea, [p.desde, p.hasta], p.minutos))
        return grupos


class Buscador:
    def __init__(self, red: RedTransporte):
        self.red = red
        self.v_max_kmh = self.velocidad_maxima(red)

    @staticmethod
    def velocidad_maxima(red: RedTransporte) -> float:
        """Velocidad (km/h) del tramo más rápido de la red: cota para la heurística."""
        v = 1.0
        for origen, arcos in red.adyacencia.items():
            for a in arcos:
                d = distancia_km(red.estaciones[origen], red.estaciones[a.destino])
                v = max(v, d / (a.minutos / 60.0))
        return v

    # --- heurística --------------------------------------------------------------
    def heuristica(self, estacion: str, destino: str) -> float:
        d = distancia_km(self.red.estaciones[estacion], self.red.estaciones[destino])
        return d / self.v_max_kmh * 60.0   # minutos

    # --- sucesores ---------------------------------------------------------------
    def sucesores(self, estado, criterio: str):
        """Genera (nuevo_estado, costo, paso) aplicando el conocimiento de la red."""
        estacion, linea_actual = estado
        for arco in self.red.adyacencia[estacion]:
            espera = 0
            if linea_actual is not None and arco.linea != linea_actual:
                clave = (estacion, linea_actual, arco.linea)
                if clave not in self.red.costo_transbordo:
                    continue      # la base de conocimiento no permite este transbordo
                espera = self.red.costo_transbordo[clave]
            paso = Paso(estacion, arco.destino, arco.linea, arco.minutos, espera)
            if criterio == "transbordos":
                costo = arco.minutos + espera + (PESO_TRANSBORDO if espera else 0)
            elif criterio == "paradas":
                costo = 1
            else:
                costo = arco.minutos + espera
            yield (arco.destino, arco.linea), costo, paso

    # --- punto de entrada ----------------------------------------------------
    def buscar(self, origen: str, destino: str, algoritmo: str = "astar", criterio: str = "tiempo") -> Resultado:
        if algoritmo not in ALGORITMOS:
            raise ValueError(f"Algoritmo desconocido: {algoritmo}. Use {', '.join(ALGORITMOS)}")
        if criterio not in CRITERIOS:
            raise ValueError(f"Criterio desconocido: {criterio}. Use {', '.join(CRITERIOS)}")
        res = Resultado(algoritmo, criterio, origen, destino, encontrado=False)
        inicio = time.perf_counter()

        if origen == destino:
            res.encontrado = True
        elif not (self.red.disponible(origen) and self.red.disponible(destino)):
            pass   # una estación cerrada no se puede usar como origen ni destino
        elif algoritmo == "bfs":
            self._amplitud(origen, destino, criterio, res)
        else:
            self._mejor_primero(origen, destino, algoritmo, criterio, res)

        res.milisegundos = (time.perf_counter() - inicio) * 1000
        return res

    # --- búsqueda en amplitud ------------------------------------------------------
    def _amplitud(self, origen, destino, criterio, res: Resultado):
        inicial = (origen, None)
        frontera = deque([inicial])
        padres = {inicial: None}
        while frontera:
            estado = frontera.popleft()
            res.nodos_expandidos += 1
            if estado[0] == destino:
                res.encontrado = True
                res.pasos = self._reconstruir(padres, estado)
                return
            for nuevo, _, paso in self.sucesores(estado, criterio):
                res.nodos_generados += 1
                if nuevo not in padres:
                    padres[nuevo] = (estado, paso)
                    frontera.append(nuevo)

    # --- costo uniforme / voraz / A* (misma estructura, distinta prioridad) --------
    def _mejor_primero(self, origen, destino, algoritmo, criterio, res: Resultado):
        usa_g = algoritmo in ("ucs", "astar")
        usa_h = algoritmo in ("voraz", "astar") and criterio != "paradas"
        desempate = itertools.count()

        def prioridad(g, estacion):
            h = self.heuristica(estacion, destino) if usa_h else 0.0
            return (g if usa_g else 0.0) + h

        inicial = (origen, None)
        mejor_g = {inicial: 0}
        padres = {inicial: None}
        frontera = [(prioridad(0, origen), next(desempate), 0, inicial)]
        cerrados = set()

        while frontera:
            _, _, g, estado = heapq.heappop(frontera)
            if estado in cerrados:
                continue
            cerrados.add(estado)
            res.nodos_expandidos += 1
            if estado[0] == destino:           # prueba de meta al EXPANDIR (garantiza optimalidad)
                res.encontrado = True
                res.pasos = self._reconstruir(padres, estado)
                return
            for nuevo, costo, paso in self.sucesores(estado, criterio):
                res.nodos_generados += 1
                g2 = g + costo
                if nuevo in cerrados or g2 >= mejor_g.get(nuevo, float("inf")):
                    continue
                if not usa_g and nuevo in padres:
                    continue                    # voraz: no reabre estados ya vistos
                mejor_g[nuevo] = g2
                padres[nuevo] = (estado, paso)
                heapq.heappush(frontera, (prioridad(g2, nuevo[0]), next(desempate), g2, nuevo))

    @staticmethod
    def _reconstruir(padres, estado) -> list[Paso]:
        pasos = []
        while padres[estado] is not None:
            estado, paso = padres[estado]
            pasos.append(paso)
        return list(reversed(pasos))
