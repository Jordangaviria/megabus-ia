"""Pruebas del motor de inferencia lógico (independientes del Megabús)."""

import unittest

from megabus.motor_logico import BaseConocimiento, ErrorLogico, Var, analizar, unificar


class TestAnalizador(unittest.TestCase):
    def test_hecho_y_regla(self):
        clausulas = analizar("""
            % comentario
            padre(juan, ana).
            abuelo(X, Z) :- padre(X, Y), padre(Y, Z).
        """)
        self.assertEqual(len(clausulas), 2)
        self.assertEqual(clausulas[0].cabeza.args, ("juan", "ana"))
        self.assertEqual(len(clausulas[1].cuerpo), 2)

    def test_tipos_de_terminos(self):
        (c,) = analizar('estacion(cuba, "Intercambiador Cuba", 4.79, -75.73).')
        self.assertEqual(c.cabeza.args, ("cuba", "Intercambiador Cuba", 4.79, -75.73))

    def test_error_sintaxis(self):
        with self.assertRaises(ErrorLogico):
            analizar("padre(juan, ana)")          # falta el punto

    def test_unificacion(self):
        X = Var("X")
        self.assertEqual(unificar((X, "b"), ("a", "b"), {}), {X: "a"})
        self.assertIsNone(unificar((X, X), ("a", "b"), {}))   # X no puede valer a y b


class TestInferencia(unittest.TestCase):
    def setUp(self):
        self.kb = BaseConocimiento()
        self.kb.cargar_texto("""
            arista(a, b). arista(b, c). arista(c, d).
            camino(X, Y) :- arista(X, Y).
            camino(X, Z) :- camino(X, Y), arista(Y, Z).
            nodo(a). nodo(b). nodo(c). nodo(d). nodo(e).
            aislado(N) :- nodo(N), no(tiene_arista(N)).
            tiene_arista(N) :- arista(N, _).
            tiene_arista(N) :- arista(_, N).
            distinto(X, Y) :- nodo(X), nodo(Y), X != Y.
        """)

    def test_regla_recursiva_cierre_transitivo(self):
        self.assertTrue(self.kb.es_verdad("camino(a, d)"))
        self.assertFalse(self.kb.es_verdad("camino(d, a)"))
        self.assertEqual(len(self.kb.consultar("camino(a, X)")), 3)

    def test_negacion_por_falla(self):
        self.assertEqual(self.kb.consultar("aislado(N)"), [{"N": "e"}])

    def test_comparacion(self):
        self.assertEqual(len(self.kb.consultar("distinto(a, Y)")), 4)

    def test_explicacion(self):
        texto = self.kb.explicar("camino(a, c)")
        self.assertIn("por regla", texto)
        self.assertIn("hecho de la base", texto)

    def test_razonamiento_no_monotono(self):
        """Al agregar un hecho, lo deducido con negación se recalcula."""
        self.assertTrue(self.kb.es_verdad("aislado(e)"))
        self.kb.agregar_hecho("arista", ("d", "e"))
        self.assertFalse(self.kb.es_verdad("aislado(e)"))
        self.assertTrue(self.kb.es_verdad("camino(a, e)"))

    def test_base_no_estratificable(self):
        kb = BaseConocimiento()
        kb.cargar_texto("p(a). q(X) :- p(X), no(r(X)). r(X) :- p(X), no(q(X)).")
        with self.assertRaises(ErrorLogico):
            kb.inferir()


if __name__ == "__main__":
    unittest.main()
