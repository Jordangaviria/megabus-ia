megabus/"""
"""
Motor de inferencia lógico (estilo Datalog / Prolog simplificado).

Permite escribir una base de conocimiento con:
  - Hechos:   tramo(l1, cuba, el_viajero, 3).
  - Reglas:   conecta(L, A, B, T) :- tramo(L, A, B, T).
  - Negación por falla:  disponible(E) :- estacion(E, _, _, _), no(cerrada(E)).
  - Comparaciones:  X != Y,  X = Y,  X < Y,  X <= Y,  X > Y,  X >= Y

Convenciones (las mismas de Prolog):
  - Las VARIABLES empiezan por mayúscula o por "_"  (L, Estacion, _).
  - Las CONSTANTES (átomos) empiezan por minúscula (cuba, l1).
  - Los textos van entre comillas dobles y los números se escriben tal cual.
  - Los comentarios empiezan con "%".

Estrategia de inferencia: ENCADENAMIENTO HACIA ADELANTE (forward chaining)
con evaluación semi-ingenua y estratificación para soportar la negación.
El motor aplica las reglas sobre los hechos conocidos hasta llegar a un punto
fijo (ya no se puede deducir nada nuevo). Cada hecho deducido guarda su
justificación, de modo que el sistema puede EXPLICAR por qué sabe algo.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, Iterator


# ---------------------------------------------------------------------------
# Representación de términos, literales y reglas
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Var:
    """Variable lógica."""
    nombre: str

    def __repr__(self) -> str:
        return _fmt(self)


@dataclass(frozen=True)
class Literal:
    """Átomo lógico: predicado(arg1, arg2, ...). Puede estar negado."""
    predicado: str
    args: tuple
    negado: bool = False

    def __repr__(self) -> str:
        texto = f"{self.predicado}({', '.join(_fmt(a) for a in self.args)})"
        return f"no({texto})" if self.negado else texto


@dataclass(frozen=True)
class Comparacion:
    """Predicado incorporado de comparación: X != Y, X < Y, ..."""
    operador: str
    izq: object
    der: object

    def __repr__(self) -> str:
        return f"{_fmt(self.izq)} {self.operador} {_fmt(self.der)}"


@dataclass
class Regla:
    cabeza: Literal
    cuerpo: list
    texto: str = ""
    numero: int = 0

    def __repr__(self) -> str:
        if not self.cuerpo:
            return f"{self.cabeza}."
        return f"{self.cabeza} :- {', '.join(map(repr, self.cuerpo))}."


def _fmt(valor) -> str:
    if isinstance(valor, Var):
        return "_" if valor.nombre.startswith("_G") else valor.nombre
    if isinstance(valor, Texto):
        return f'"{valor}"'
    return str(valor)


class Texto(str):
    """Cadena entre comillas (se distingue de un átomo al imprimir)."""


class ErrorLogico(Exception):
    pass


# ---------------------------------------------------------------------------
# Analizador léxico y sintáctico
# ---------------------------------------------------------------------------

_TOKENS = re.compile(
    r"""
    (?P<espacio>\s+)
  | (?P<comentario>%[^\n]*)
  | (?P<texto>"[^"]*")
  | (?P<numero>-?\d+(?:\.\d+)?)
  | (?P<si>:-)
  | (?P<op>!=|<=|>=|<|>|=)
  | (?P<nombre>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<simbolo>[(),.])
    """,
    re.VERBOSE,
)


def _tokenizar(texto: str) -> list[tuple[str, str, int]]:
    tokens, pos, linea = [], 0, 1
    while pos < len(texto):
        m = _TOKENS.match(texto, pos)
        if not m:
            raise ErrorLogico(f"Línea {linea}: carácter inesperado {texto[pos]!r}")
        tipo = m.lastgroup
        valor = m.group(tipo)
        if tipo not in ("espacio", "comentario"):
            tokens.append((tipo, valor, linea))
        linea += valor.count("\n")
        pos = m.end()
    return tokens


class _Parser:
    def __init__(self, texto: str):
        self.tokens = _tokenizar(texto)
        self.i = 0
        self._anonimas = 0

    # utilidades -------------------------------------------------------------
    def _ver(self):
        return self.tokens[self.i] if self.i < len(self.tokens) else (None, None, -1)

    def _tomar(self, valor=None, tipo=None):
        t = self._ver()
        if t[0] is None:
            raise ErrorLogico("Fin de texto inesperado (¿falta un punto final?)")
        if (valor is not None and t[1] != valor) or (tipo is not None and t[0] != tipo):
            esperado = valor or tipo
            raise ErrorLogico(f"Línea {t[2]}: se esperaba {esperado!r} y llegó {t[1]!r}")
        self.i += 1
        return t

    # gramática --------------------------------------------------------------
    def clausulas(self) -> list[Regla]:
        reglas = []
        while self._ver()[0] is not None:
            reglas.append(self.clausula())
        return reglas

    def clausula(self) -> Regla:
        self._anonimas = 0
        cabeza = self.literal()
        if cabeza.negado:
            raise ErrorLogico("La cabeza de una regla no puede estar negada")
        cuerpo = []
        if self._ver()[1] == ":-":
            self._tomar(":-")
            cuerpo.append(self.objetivo())
            while self._ver()[1] == ",":
                self._tomar(",")
                cuerpo.append(self.objetivo())
        self._tomar(".")
        return Regla(cabeza, cuerpo)

    def objetivo(self):
        # ¿Es una comparación?  termino OP termino
        if self.i + 1 < len(self.tokens) and self.tokens[self.i + 1][0] == "op":
            izq = self.termino()
            op = self._tomar(tipo="op")[1]
            der = self.termino()
            return Comparacion(op, izq, der)
        return self.literal()

    def literal(self) -> Literal:
        nombre = self._tomar(tipo="nombre")[1]
        if nombre == "no" and self._ver()[1] == "(":
            self._tomar("(")
            interno = self.literal()
            self._tomar(")")
            return Literal(interno.predicado, interno.args, negado=True)
        args = []
        if self._ver()[1] == "(":
            self._tomar("(")
            args.append(self.termino())
            while self._ver()[1] == ",":
                self._tomar(",")
                args.append(self.termino())
            self._tomar(")")
        return Literal(nombre, tuple(args))

    def termino(self):
        tipo, valor, linea = self._tomar()
        if tipo == "texto":
            return Texto(valor[1:-1])
        if tipo == "numero":
            return float(valor) if "." in valor else int(valor)
        if tipo == "nombre":
            if valor == "_":
                self._anonimas += 1
                return Var(f"_G{self._anonimas}")
            if valor[0].isupper() or valor[0] == "_":
                return Var(valor)
            return valor
        raise ErrorLogico(f"Línea {linea}: término inválido {valor!r}")


def analizar(texto: str) -> list[Regla]:
    """Convierte texto en lenguaje lógico a una lista de cláusulas."""
    return _Parser(texto).clausulas()


def analizar_literal(texto: str) -> Literal:
    p = _Parser(texto.strip().rstrip("."))
    lit = p.literal()
    if p._ver()[0] is not None:
        raise ErrorLogico(f"Consulta mal formada: {texto!r}")
    return lit


# ---------------------------------------------------------------------------
# Unificación
# ---------------------------------------------------------------------------

def _resolver(t, ligaduras: dict):
    while isinstance(t, Var) and t in ligaduras:
        t = ligaduras[t]
    return t


def unificar(patron: tuple, hecho: tuple, ligaduras: dict) -> dict | None:
    """Unifica los argumentos de un literal con un hecho (sin variables)."""
    if len(patron) != len(hecho):
        return None
    nuevas = dict(ligaduras)
    for p, h in zip(patron, hecho):
        p = _resolver(p, nuevas)
        if isinstance(p, Var):
            nuevas[p] = h
        elif p != h:
            return None
    return nuevas


def _instanciar(args: tuple, ligaduras: dict) -> tuple:
    salida = []
    for a in args:
        v = _resolver(a, ligaduras)
        if isinstance(v, Var):
            raise ErrorLogico(f"Variable sin ligar {v.nombre} en la cabeza de una regla")
        salida.append(v)
    return tuple(salida)


_OPERADORES = {
    "=": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
    "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
}


# ---------------------------------------------------------------------------
# Base de conocimiento + motor de inferencia
# ---------------------------------------------------------------------------

@dataclass
class Justificacion:
    regla: Regla | None          # None => hecho declarado en la base
    premisas: tuple = field(default_factory=tuple)


class BaseConocimiento:
    """Almacena hechos y reglas y deduce nuevo conocimiento."""

    def __init__(self):
        self.reglas: list[Regla] = []
        self.hechos: dict[str, set[tuple]] = {}
        self._indice: dict[tuple[str, int], dict[object, list[tuple]]] = {}
        self.justificaciones: dict[tuple[str, tuple], Justificacion] = {}
        self._inferido = False
        self.iteraciones = 0

    # --- carga -------------------------------------------------------------
    def cargar_texto(self, texto: str) -> None:
        for clausula in analizar(texto):
            if clausula.cuerpo:
                clausula.numero = len(self.reglas) + 1
                self.reglas.append(clausula)
            else:
                if any(isinstance(a, Var) for a in clausula.cabeza.args):
                    raise ErrorLogico(f"Un hecho no puede tener variables: {clausula}")
                self.agregar_hecho(clausula.cabeza.predicado, clausula.cabeza.args)
        self._inferido = False

    def cargar_archivo(self, ruta) -> None:
        with open(ruta, encoding="utf-8") as f:
            self.cargar_texto(f.read())

    def agregar_hecho(self, predicado: str, args: Iterable, justificacion: Justificacion | None = None) -> bool:
        args = tuple(args)
        conjunto = self.hechos.setdefault(predicado, set())
        if args in conjunto:
            return False
        conjunto.add(args)
        for pos, valor in enumerate(args):
            self._indice.setdefault((predicado, pos), {}).setdefault(valor, []).append(args)
        self.justificaciones[(predicado, args)] = justificacion or Justificacion(None)
        self._inferido = False
        return True

    # --- estratificación (necesaria para la negación) -----------------------
    def _estratos(self) -> list[list[Regla]]:
        derivados = {r.cabeza.predicado for r in self.reglas}
        nivel = {p: 0 for p in derivados}
        limite = len(derivados) + 1
        cambio = True
        while cambio:
            cambio = False
            for r in self.reglas:
                h = r.cabeza.predicado
                for lit in r.cuerpo:
                    if not isinstance(lit, Literal) or lit.predicado not in derivados:
                        continue
                    requerido = nivel[lit.predicado] + (1 if lit.negado else 0)
                    if requerido > nivel[h]:
                        nivel[h] = requerido
                        cambio = True
                        if nivel[h] > limite:
                            raise ErrorLogico(
                                f"La base no es estratificable: '{h}' depende de su propia negación")
        estratos: dict[int, list[Regla]] = {}
        for r in self.reglas:
            estratos.setdefault(nivel[r.cabeza.predicado], []).append(r)
        return [estratos[k] for k in sorted(estratos)]

    # --- evaluación del cuerpo de una regla ---------------------------------
    def _candidatos(self, lit: Literal, ligaduras: dict, fuente: dict | None):
        """Hechos que podrían unificar con lit (usa índice si hay args ligados)."""
        if fuente is not None:                       # delta (semi-ingenua)
            return fuente.get(lit.predicado, ())
        for pos, a in enumerate(lit.args):
            v = _resolver(a, ligaduras)
            if not isinstance(v, Var):
                return self._indice.get((lit.predicado, pos), {}).get(v, ())
        return self.hechos.get(lit.predicado, ())

    def _evaluar(self, cuerpo: list, ligaduras: dict, premisas: tuple,
                 delta: dict | None = None, pos_delta: int = -1) -> Iterator[tuple[dict, tuple]]:
        if not cuerpo:
            yield ligaduras, premisas
            return
        primero, resto = cuerpo[0], cuerpo[1:]
        sig_delta = pos_delta - 1

        if isinstance(primero, Comparacion):
            a = _resolver(primero.izq, ligaduras)
            b = _resolver(primero.der, ligaduras)
            if isinstance(a, Var) or isinstance(b, Var):
                raise ErrorLogico(f"Comparación con variable sin ligar: {primero}")
            if _OPERADORES[primero.operador](a, b):
                yield from self._evaluar(resto, ligaduras, premisas, delta, sig_delta)
            return

        if primero.negado:
            args = _instanciar(primero.args, ligaduras)
            if args not in self.hechos.get(primero.predicado, set()):
                instanciado = Literal(primero.predicado, args, negado=True)
                yield from self._evaluar(resto, ligaduras, premisas + (instanciado,), delta, sig_delta)
            return

        fuente = delta if pos_delta == 0 else None
        for hecho in list(self._candidatos(primero, ligaduras, fuente)):
            nuevas = unificar(primero.args, hecho, ligaduras)
            if nuevas is not None:
                yield from self._evaluar(resto, nuevas, premisas + ((primero.predicado, hecho),),
                                         delta, sig_delta)

    # --- encadenamiento hacia adelante --------------------------------------
    def inferir(self) -> int:
        """Aplica las reglas hasta el punto fijo. Devuelve # de hechos deducidos."""
        nuevos_total = 0
        self.iteraciones = 0
        self._reiniciar_a_hechos_base()
        for estrato in self._estratos():
            preds_estrato = {r.cabeza.predicado for r in estrato}
            # Primera pasada: evaluación completa
            delta = self._aplicar(estrato, None)
            nuevos_total += sum(len(v) for v in delta.values())
            # Pasadas siguientes: solo combinaciones con algún hecho nuevo
            while delta:
                self.iteraciones += 1
                delta = self._aplicar(estrato, delta, preds_estrato)
                nuevos_total += sum(len(v) for v in delta.values())
        self._inferido = True
        return nuevos_total

    def _reiniciar_a_hechos_base(self) -> None:
        """Descarta lo deducido antes (la negación hace que el razonamiento no sea
        monótono: si se agrega cerrada(x), conclusiones previas pueden dejar de valer)."""
        base = [clave for clave, j in self.justificaciones.items() if j.regla is None]
        self.hechos, self._indice, self.justificaciones = {}, {}, {}
        for pred, args in base:
            self.agregar_hecho(pred, args)

    def _aplicar(self, reglas, delta, preds_estrato=None) -> dict:
        nuevo: dict[str, set] = {}
        for regla in reglas:
            if delta is None:
                posiciones = [-1]
            else:
                posiciones = [i for i, lit in enumerate(regla.cuerpo)
                              if isinstance(lit, Literal) and not lit.negado
                              and lit.predicado in preds_estrato]
            for pos in posiciones:
                resultados = list(self._evaluar(regla.cuerpo, {}, (), delta, pos))
                for lig, premisas in resultados:
                    args = _instanciar(regla.cabeza.args, lig)
                    if self.agregar_hecho(regla.cabeza.predicado, args,
                                          Justificacion(regla, premisas)):
                        nuevo.setdefault(regla.cabeza.predicado, set()).add(args)
        return nuevo

    # --- consultas -----------------------------------------------------------
    def consultar(self, consulta: str | Literal) -> list[dict[str, object]]:
        """Devuelve las ligaduras que satisfacen la consulta. Ej: 'transbordo(E, l1, L)'."""
        if not self._inferido:
            self.inferir()
        lit = analizar_literal(consulta) if isinstance(consulta, str) else consulta
        salida = []
        for lig, _ in self._evaluar([lit], {}, ()):
            fila = {v.nombre: _resolver(v, lig) for v in lit.args
                    if isinstance(v, Var) and not v.nombre.startswith("_G")}
            if fila not in salida:
                salida.append(fila)
        return salida

    def es_verdad(self, consulta: str) -> bool:
        return bool(self.consultar(consulta))

    def total_hechos(self) -> int:
        return sum(len(v) for v in self.hechos.values())

    # --- explicación -----------------------------------------------------------
    def explicar(self, consulta: str, profundidad: int = 3) -> str:
        """Construye un árbol de prueba (por qué el sistema cree el hecho)."""
        if not self._inferido:
            self.inferir()
        lit = analizar_literal(consulta)
        if any(isinstance(a, Var) for a in lit.args):
            filas = self.consultar(lit)
            if not filas:
                return f"No se puede demostrar: {lit}"
            lit = Literal(lit.predicado, tuple(
                filas[0].get(a.nombre, a) if isinstance(a, Var) else a for a in lit.args))
        lineas: list[str] = []
        self._explicar((lit.predicado, lit.args), 0, profundidad, lineas)
        return "\n".join(lineas)

    def _explicar(self, clave, nivel, maximo, lineas):
        pred, args = clave
        sangria = "   " * nivel + ("└─ " if nivel else "")
        texto = repr(Literal(pred, args))
        just = self.justificaciones.get(clave)
        if just is None:
            lineas.append(f"{sangria}{texto}   [NO DEMOSTRABLE]")
            return
        if just.regla is None:
            lineas.append(f"{sangria}{texto}   [hecho de la base]")
            return
        lineas.append(f"{sangria}{texto}   [por regla R{just.regla.numero}: {just.regla}]")
        if nivel + 1 >= maximo:
            return
        for p in just.premisas:
            if isinstance(p, Literal):  # premisa negada (negación por falla)
                lineas.append("   " * (nivel + 1) + f"└─ {p}   [cierto: no se pudo demostrar lo contrario]")
            else:
                self._explicar(p, nivel + 1, maximo, lineas)
