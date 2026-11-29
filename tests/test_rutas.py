"""Pruebas de la base de conocimiento del Megabús y de los algoritmos de búsqueda."""

import itertools
import unittest

from megabus.busqueda import ALGORITMOS, Buscador
from megabus.red import RedTransporte, distancia_km


class TestBaseConocimiento(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.red = RedTransporte()

    def test_tramos_referencian_estaciones_existentes(self):
        for f in self.red.kb.consultar("conecta(L, A, B, T)"):
            self.assertIn(f["A"], self.red.estaciones)
            self.assertIn(f["B"], self.red.estaciones)
            self.assertGreater(f["T"], 0)

    def test_red_conexa(self):
        """La regla recursiva alcanzable/2 demuestra que todo está conectado."""
        for a, b in itertools.permutations(self.red.estaciones, 2):
            self.assertTrue(self.red.kb.es_verdad(f"alcanzable({a}, {b})"), f"{a} -> {b}")

    def test_circular_l3_es_unidireccional(self):
        self.assertTrue(self.red.kb.es_verdad("conecta(l3, la_ruana, maraya, T)"))
        self.assertFalse(self.red.kb.es_verdad("conecta(l3, maraya, la_ruana, T)"))

    def test_costos_de_transbordo_deducidos(self):
        c = self.red.costo_transbordo
        self.assertEqual(c[("cuba", "l1", "l2")], 3)          # intercambiador
        self.assertEqual(c[("villavicencio", "l1", "l2")], 5)  # estación sencilla
        self.assertEqual(c[("parque_olaya", "l1", "mc")], 7)   # bus <-> cable
        self.assertNotIn(("consota", "l1", "l2"), c)            # L2 no pasa por Consota

    def test_estaciones_estrategicas(self):
        estrategicas = {f["E"] for f in self.red.kb.consultar("estrategica(E)")}
        self.assertEqual(estrategicas, {"cuba", "el_viajero", "aeropuerto", "batallon", "maraya"})

    def test_resolver_nombres(self):
        self.assertEqual(self.red.resolver_estacion("Batallón"), "batallon")
        self.assertEqual(self.red.resolver_estacion("batallon"), "batallon")
        self.assertEqual(self.red.resolver_estacion("santa monica"), "santa_monica")
        self.assertEqual(self.red.resolver_estacion("Palacio"), "palacio_justicia")
        with self.assertRaises(ValueError):
            self.red.resolver_estacion("Estación inventada")


class TestHeuristica(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.red = RedTransporte()
        cls.b = Buscador(cls.red)

    def test_heuristica_consistente(self):
        """h(A) <= costo(A,B) + h(B) para todo tramo y destino => admisible."""
        for destino in self.red.estaciones:
            for a, arcos in self.red.adyacencia.items():
                for arco in arcos:
                    self.assertLessEqual(
                        self.b.heuristica(a, destino),
                        arco.minutos + self.b.heuristica(arco.destino, destino) + 1e-9)

    def test_heuristica_cero_en_meta(self):
        self.assertEqual(self.b.heuristica("cam", "cam"), 0)


class TestBusqueda(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.red = RedTransporte()
        cls.b = Buscador(cls.red)

    def test_astar_es_optimo_en_todos_los_pares(self):
        """A* debe dar el mismo costo que Costo Uniforme en las 1.482 parejas."""
        for o, d in itertools.permutations(self.red.estaciones, 2):
            a = self.b.buscar(o, d, "astar")
            u = self.b.buscar(o, d, "ucs")
            self.assertTrue(a.encontrado)
            self.assertEqual(a.tiempo_total, u.tiempo_total, f"{o} -> {d}")
            self.assertLessEqual(a.nodos_expandidos, u.nodos_expandidos, f"{o} -> {d}")

    def test_voraz_nunca_mejora_al_optimo(self):
        for o, d in itertools.permutations(self.red.estaciones, 2):
            self.assertGreaterEqual(self.b.buscar(o, d, "voraz").tiempo_total,
                                    self.b.buscar(o, d, "astar").tiempo_total)

    def test_bfs_minimiza_paradas(self):
        for o, d in [("cuba", "dosquebradas"), ("mercados", "milan"), ("tokio", "turin")]:
            bfs = self.b.buscar(o, d, "bfs")
            for alg in ALGORITMOS:
                self.assertLessEqual(bfs.paradas, self.b.buscar(o, d, alg).paradas)

    def test_ruta_cuba_dosquebradas_directa_por_l1(self):
        r = self.b.buscar("cuba", "dosquebradas")
        self.assertEqual({p.linea for p in r.pasos}, {"l1"})
        self.assertEqual(r.transbordos, 0)

    def test_ruta_con_transbordo_a_megacable(self):
        r = self.b.buscar("el_viajero", "villa_santana")
        self.assertEqual(r.transbordos, 1)
        self.assertEqual(r.pasos[-1].linea, "mc")
        self.assertIn("parque_olaya", [p.desde for p in r.pasos if p.transbordo_min])

    def test_criterio_transbordos(self):
        for o, d in itertools.permutations(self.red.estaciones, 2):
            t = self.b.buscar(o, d, "astar", "transbordos")
            self.assertLessEqual(t.transbordos, self.b.buscar(o, d, "astar", "tiempo").transbordos)

    def test_camino_valido(self):
        """Cada paso debe corresponder a una conexión activa deducida por el motor."""
        r = self.b.buscar("batallon", "palacio_justicia")
        for p in r.pasos:
            self.assertTrue(self.red.kb.es_verdad(f"conexion_activa({p.linea}, {p.desde}, {p.hasta}, {p.minutos})"))
        self.assertEqual(r.pasos[0].desde, "batallon")
        self.assertEqual(r.pasos[-1].hasta, "palacio_justicia")

    def test_mismo_origen_y_destino(self):
        r = self.b.buscar("cam", "cam")
        self.assertTrue(r.encontrado)
        self.assertEqual(r.tiempo_total, 0)


class TestEstacionesCerradas(unittest.TestCase):
    def test_desvio_por_estacion_cerrada(self):
        normal = Buscador(RedTransporte()).buscar("cuba", "dosquebradas")
        red = RedTransporte(cerradas=["Parque Olaya"])
        desvio = Buscador(red).buscar("cuba", "dosquebradas")
        self.assertTrue(desvio.encontrado)
        self.assertNotIn("parque_olaya", [p.hasta for p in desvio.pasos])
        self.assertGreaterEqual(desvio.tiempo_total, normal.tiempo_total)
        self.assertFalse(red.disponible("parque_olaya"))

    def test_sin_ruta_cuando_se_aisla_destino(self):
        red = RedTransporte(cerradas=["Tokio"])
        r = Buscador(red).buscar("cuba", "villa_santana")
        self.assertFalse(r.encontrado)
        self.assertFalse(red.kb.es_verdad("alcanzable(cuba, villa_santana)"))

    def test_estacion_cerrada_como_destino(self):
        red = RedTransporte(cerradas=["CAM"])
        self.assertFalse(Buscador(red).buscar("cuba", "cam").encontrado)


if __name__ == "__main__":
    unittest.main()
