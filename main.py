#!/usr/bin/env python3
"""
Sistema inteligente basado en conocimiento para encontrar la mejor ruta en el
Megabús (Pereira - Dosquebradas).

Ejemplos:
  python main.py                                   # modo interactivo (menú)
  python main.py --origen "Cuba" --destino "CAM"
  python main.py -o "El Viajero" -d "Villa Santana" --criterio transbordos
  python main.py -o cuba -d dosquebradas --algoritmo todos
  python main.py -o turin -d maraya --cerrar "La Ruana"
  python main.py -o cuba -d tokio --explicar
  python main.py --listar
  python main.py --consulta "transbordo(E, l1, mc)"
  python main.py --explicar-hecho "costo_transbordo(parque_olaya, l1, mc, C)"
"""

from __future__ import annotations

import argparse
import sys

from megabus.busqueda import ALGORITMOS, CRITERIOS, NOMBRES_ALGORITMO, Buscador, Resultado
from megabus.motor_logico import ErrorLogico
from megabus.red import RedTransporte

LINEA = "─" * 72


def _configurar_consola() -> None:
    # Evita errores con tildes/símbolos en la consola de Windows
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


# ---------------------------------------------------------------------------
# Presentación de resultados
# ---------------------------------------------------------------------------

def _paradas(n: int) -> str:
    return f"{n} parada" if n == 1 else f"{n} paradas"


def imprimir_resultado(red: RedTransporte, r: Resultado) -> None:
    print(LINEA)
    print(f" Ruta: {red.nombre(r.origen)}  →  {red.nombre(r.destino)}")
    print(f" Algoritmo: {NOMBRES_ALGORITMO[r.algoritmo]}   |   Criterio: {r.criterio}")
    print(LINEA)
    if not r.encontrado:
        print(" ✗ No existe una ruta con las condiciones actuales de la red.")
        if red.cerradas:
            print("   Estaciones cerradas: " + ", ".join(red.nombre(c) for c in red.cerradas))
        print(f" Nodos expandidos: {r.nodos_expandidos}")
        return
    if not r.pasos:
        print(" Origen y destino son la misma estación. ¡Ya llegó!")
        return
    grupos = r.tramos_por_linea()
    indice_paso = 0
    for i, (linea, estaciones, minutos) in enumerate(grupos, 1):
        nombres = [red.nombre(e) for e in estaciones]
        print(f" {i}. Tome {red.lineas[linea]}")
        print(f"    Desde {nombres[0]} hasta {nombres[-1]}  ({_paradas(len(estaciones) - 1)}, {minutos} min)")
        if len(nombres) > 2:
            print(f"    Pasa por: {', '.join(nombres[1:-1])}")
        indice_paso += len(estaciones) - 1
        if i < len(grupos):
            espera = r.pasos[indice_paso].transbordo_min
            print(f"    ↳ Transbordo en {nombres[-1]} (espera estimada {espera} min)")
    print(LINEA)
    print(f" Tiempo total estimado : {r.tiempo_total} min "
          f"(viaje {r.tiempo_viaje} + transbordos {r.tiempo_transbordos})")
    print(f" Paradas / Transbordos : {r.paradas} / {r.transbordos}")
    print(f" Nodos expandidos      : {r.nodos_expandidos}   (generados: {r.nodos_generados}, "
          f"{r.milisegundos:.2f} ms)")


def imprimir_comparacion(red: RedTransporte, resultados: list[Resultado]) -> None:
    print(LINEA)
    print(" COMPARACIÓN DE ESTRATEGIAS DE BÚSQUEDA")
    print(LINEA)
    print(f" {'Algoritmo':<28}{'Tiempo':>8}{'Paradas':>9}{'Transb.':>9}{'Expand.':>9}{'ms':>8}")
    for r in resultados:
        if r.encontrado:
            print(f" {NOMBRES_ALGORITMO[r.algoritmo]:<28}{r.tiempo_total:>6}m{r.paradas:>9}"
                  f"{r.transbordos:>9}{r.nodos_expandidos:>9}{r.milisegundos:>8.2f}")
        else:
            print(f" {NOMBRES_ALGORITMO[r.algoritmo]:<28}{'sin ruta':>8}")


def explicar_ruta(red: RedTransporte, r: Resultado) -> None:
    """Muestra el razonamiento lógico que respalda la ruta encontrada."""
    print(LINEA)
    print(" EXPLICACIÓN (¿por qué el sistema cree que esta ruta es válida?)")
    print(LINEA)
    kb = red.kb
    if not r.pasos:
        return
    lineas_usadas = sorted({p.linea for p in r.pasos})
    if len(lineas_usadas) == 1:
        print(kb.explicar(f"ruta_directa({lineas_usadas[0]}, {r.origen}, {r.destino})", profundidad=2))
    else:
        print(kb.explicar(f"alcanzable({r.origen}, {r.destino})", profundidad=2))
    for p in r.pasos:
        if p.transbordo_min:
            anterior = next(q.linea for q in reversed(r.pasos[:r.pasos.index(p)]))
            print()
            print(kb.explicar(f"costo_transbordo({p.desde}, {anterior}, {p.linea}, C)", profundidad=3))
    print()
    print(kb.explicar(f"conexion_activa({r.pasos[0].linea}, {r.pasos[0].desde}, {r.pasos[0].hasta}, T)",
                      profundidad=3))


def listar(red: RedTransporte) -> None:
    print(LINEA)
    print(f" Base de conocimiento: {red.hechos_base} hechos declarados, "
          f"{len(red.kb.reglas)} reglas, {red.hechos_deducidos} hechos deducidos")
    print(LINEA)
    for lid, nombre in red.lineas.items():
        print(f" [{lid}] {nombre}")
    print(LINEA)
    for e in sorted(red.estaciones.values(), key=lambda x: x.nombre):
        marca = " (CERRADA)" if not red.disponible(e.id) else ""
        print(f" {e.nombre:<30} id={e.id:<18} líneas: {', '.join(red.lineas_de(e.id)) or '-'}{marca}")


# ---------------------------------------------------------------------------
# Modo interactivo
# ---------------------------------------------------------------------------

def _pedir_estacion(red: RedTransporte, mensaje: str) -> str:
    while True:
        texto = input(mensaje).strip()
        if not texto:
            continue
        try:
            return red.resolver_estacion(texto)
        except ValueError as e:
            print(f"   {e}")


def modo_interactivo(cerradas: list[str]) -> None:
    red = RedTransporte(cerradas=cerradas)
    buscador = Buscador(red)
    print("=" * 72)
    print("  SISTEMA EXPERTO DE RUTAS - MEGABÚS PEREIRA / DOSQUEBRADAS")
    print("=" * 72)
    while True:
        print("\n 1) Buscar mejor ruta   2) Comparar algoritmos   3) Listar estaciones")
        print(" 4) Consulta lógica     5) Cerrar/abrir estación  0) Salir")
        opcion = input(" Opción: ").strip()
        try:
            if opcion == "0":
                break
            if opcion in ("1", "2"):
                o = _pedir_estacion(red, " Estación de origen : ")
                d = _pedir_estacion(red, " Estación de destino: ")
                crit = input(f" Criterio {CRITERIOS} [tiempo]: ").strip() or "tiempo"
                if opcion == "1":
                    r = buscador.buscar(o, d, "astar", crit)
                    imprimir_resultado(red, r)
                    if input(" ¿Ver explicación lógica? (s/n): ").strip().lower() == "s":
                        explicar_ruta(red, r)
                else:
                    imprimir_comparacion(red, [buscador.buscar(o, d, a, crit) for a in ALGORITMOS])
            elif opcion == "3":
                listar(red)
            elif opcion == "4":
                q = input(" Consulta (ej. transbordo(E, l1, mc)): ")
                filas = red.kb.consultar(q)
                print(f" {len(filas)} respuesta(s)")
                for f in filas[:40]:
                    print("  ", f if f else "Verdadero")
            elif opcion == "5":
                e = _pedir_estacion(red, " Estación: ")
                cerradas = [c for c in red.cerradas if c != e] if e in red.cerradas else red.cerradas + [e]
                red = RedTransporte(cerradas=cerradas)
                buscador = Buscador(red)
                estado = "CERRADA" if e in cerradas else "ABIERTA"
                print(f" {red.nombre(e)} ahora está {estado}. La base se volvió a inferir.")
        except (ValueError, ErrorLogico) as e:
            print(f" Error: {e}")
        except (EOFError, KeyboardInterrupt):
            print("\n Hasta pronto.")
            break


# ---------------------------------------------------------------------------
# Línea de comandos
# ---------------------------------------------------------------------------

def construir_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Mejor ruta en el Megabús usando reglas lógicas y búsqueda heurística.",
        formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("-o", "--origen", help="Estación de origen (nombre o id)")
    p.add_argument("-d", "--destino", help="Estación de destino (nombre o id)")
    p.add_argument("-c", "--criterio", choices=CRITERIOS, default="tiempo",
                   help="Qué significa 'mejor ruta' (por defecto: tiempo)")
    p.add_argument("-a", "--algoritmo", choices=ALGORITMOS + ("todos",), default="astar",
                   help="Estrategia de búsqueda (por defecto: astar)")
    p.add_argument("--cerrar", action="append", default=[], metavar="ESTACION",
                   help="Marca una estación como cerrada (se puede repetir)")
    p.add_argument("--explicar", action="store_true", help="Muestra el razonamiento lógico de la ruta")
    p.add_argument("--listar", action="store_true", help="Lista estaciones y líneas")
    p.add_argument("--consulta", metavar="LITERAL", help="Consulta lógica a la base, ej. 'sirve(L, maraya)'")
    p.add_argument("--explicar-hecho", metavar="LITERAL", help="Árbol de prueba de un hecho")
    return p


def main(argv=None) -> int:
    _configurar_consola()
    args = construir_parser().parse_args(argv)
    try:
        if not any([args.origen, args.destino, args.listar, args.consulta, args.explicar_hecho]):
            modo_interactivo(args.cerrar)
            return 0
        red = RedTransporte(cerradas=args.cerrar)
        if args.listar:
            listar(red)
        if args.consulta:
            filas = red.kb.consultar(args.consulta)
            print(f"{len(filas)} respuesta(s) para {args.consulta}")
            for f in filas:
                print("  ", f if f else "Verdadero")
        if args.explicar_hecho:
            print(red.kb.explicar(args.explicar_hecho, profundidad=4))
        if args.origen or args.destino:
            if not (args.origen and args.destino):
                print("Debe indicar --origen y --destino.", file=sys.stderr)
                return 2
            o, d = red.resolver_estacion(args.origen), red.resolver_estacion(args.destino)
            buscador = Buscador(red)
            if args.algoritmo == "todos":
                resultados = [buscador.buscar(o, d, a, args.criterio) for a in ALGORITMOS]
                imprimir_resultado(red, resultados[0])
                imprimir_comparacion(red, resultados)
                r = resultados[0]
            else:
                r = buscador.buscar(o, d, args.algoritmo, args.criterio)
                imprimir_resultado(red, r)
            if args.explicar and r.encontrado:
                explicar_ruta(red, r)
            return 0 if r.encontrado else 1
        return 0
    except (ValueError, ErrorLogico) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
