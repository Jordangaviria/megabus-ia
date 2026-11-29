# Sistema inteligente de rutas – Megabús Pereira / Dosquebradas

**Curso:** Inteligencia Artificial – Actividad 2: Búsqueda y sistemas basados en reglas
**Autor:** Jordan Rafael Mosquera Gaviria
**Lenguaje:** Python 3.9 o superior (sin librerías externas)

Sistema basado en conocimiento que encuentra la **mejor ruta para ir de un punto A a un punto B**
en el sistema de transporte masivo Megabús (Pereira – Dosquebradas), incluido el Megacable.

El sistema tiene tres partes separadas, como un sistema experto clásico:

| Componente | Archivo | Qué hace |
|---|---|---|
| **Base de conocimiento** | `megabus/conocimiento/megabus.kb` | Hechos (estaciones, líneas, tramos, tiempos) y **reglas lógicas** escritas en un lenguaje tipo Prolog/Datalog |
| **Motor de inferencia** | `megabus/motor_logico.py` | Lee las reglas, deduce conocimiento nuevo por **encadenamiento hacia adelante** y explica sus conclusiones |
| **Búsqueda** | `megabus/busqueda.py` | Recorre el espacio de estados con **A\***, Costo uniforme, Voraz y Amplitud (BFS) |
| Interfaz | `main.py` | Línea de comandos y menú interactivo |

---

## 1. Instalación

```bash
git clone <URL-DEL-REPOSITORIO>
cd megabus-ia
python --version        # debe ser 3.9 o superior
```

No hay que instalar nada más: solo se usa la biblioteca estándar de Python.

**Sin instalar nada en el computador:** en la página del repositorio en GitHub, botón **Code → Codespaces →
Create codespace on main**. Se abre VS Code en el navegador con Python listo; ahí se ejecutan los mismos comandos
en la terminal.

## 2. Ejecución

### Modo interactivo (menú)

```bash
python main.py
```

### Modo comandos

```bash
# Mejor ruta (por defecto: A* y criterio "menor tiempo")
python main.py --origen "Cuba" --destino "CAM"

# Ruta con transbordo al Megacable y explicación lógica del resultado
python main.py -o "El Viajero" -d "Villa Santana" --explicar

# Comparar los 4 algoritmos de búsqueda
python main.py -o "Mercados" -d "Milán" --algoritmo todos

# Otro criterio de "mejor ruta": menos transbordos o menos paradas
python main.py -o "Batallón" -d "Palacio de Justicia" --criterio transbordos

# Estación cerrada (obras, evento): el sistema re-infiere y busca un desvío
python main.py -o cuba -d dosquebradas --cerrar "Parque Olaya"

# Listar estaciones y líneas
python main.py --listar

# Consultas lógicas directas a la base de conocimiento
python main.py --consulta "transbordo(E, l1, mc)"
python main.py --consulta "estrategica(E)"
python main.py --explicar-hecho "costo_transbordo(parque_olaya, l1, mc, C)"
```

Los nombres de estación se aceptan con o sin tildes, en mayúscula o minúscula y de forma parcial
(`"palacio"` → Palacio de Justicia). Si el nombre no existe, el sistema sugiere el más parecido.

| Opción | Valores | Descripción |
|---|---|---|
| `-o`, `--origen` | nombre o id | Estación de salida |
| `-d`, `--destino` | nombre o id | Estación de llegada |
| `-c`, `--criterio` | `tiempo` (defecto), `transbordos`, `paradas` | Qué significa "mejor ruta" |
| `-a`, `--algoritmo` | `astar` (defecto), `ucs`, `voraz`, `bfs`, `todos` | Estrategia de búsqueda |
| `--cerrar` | nombre (repetible) | Declara la estación como cerrada |
| `--explicar` | — | Muestra el árbol de prueba lógico |
| `--listar` | — | Lista estaciones y líneas |
| `--consulta` | literal lógico | Consulta la base, p. ej. `sirve(L, maraya)` |

## 3. Pruebas

```bash
python -m unittest -v
```

Son 29 pruebas automáticas: motor lógico (sintaxis, unificación, recursión, negación,
estratificación), integridad de la base de conocimiento, admisibilidad de la heurística,
optimalidad de A\* en las 1.482 parejas origen-destino y manejo de estaciones cerradas.
Los resultados están documentados en `docs/Pruebas_Megabus_IA.pdf`.

---

## 4. Representación del conocimiento

La base usa lógica de primer orden restringida a **cláusulas de Horn** (como Prolog):

```prolog
% Hechos
tramo(l1, cuba, el_viajero, 3).          % Línea 1: Cuba -> El Viajero, 3 min
tipo(cuba, intercambiador).
modo(mc, cable).

% Reglas  (cabeza :- condición1, condición2, ...)
conecta(L, B, A, T) :- tramo(L, A, B, T).                        % doble sentido
disponible(E) :- estacion(E, _, _, _), no(cerrada(E)).          % negación por falla
transbordo(E, L1, L2) :- sirve(L1, E), sirve(L2, E), L1 != L2.
costo_transbordo(E, L1, L2, 7) :- transbordo(E, L1, L2), no(mismo_modo(L1, L2)).
alcanzable(A, C) :- alcanzable(A, B), conexion_activa(_, B, C, _), A != C.  % recursiva
```

Lo que expresan las reglas:

1. Los tramos se recorren en ambos sentidos, salvo el **circuito del centro de la Línea 3**, que es de sentido único.
2. Una estación está **disponible** si no está cerrada; solo se usan conexiones entre estaciones disponibles.
3. Hay **transbordo** posible donde se cruzan dos líneas distintas.
4. El **costo del transbordo** depende del conocimiento: 3 min en intercambiador, 5 min en estación sencilla
   y 7 min si se cambia de bus a cable.
5. `ruta_directa/3` y `alcanzable/2` son reglas **recursivas** (cierre transitivo): el motor sabe si hay ruta
   antes de buscarla.
6. `estrategica/1` identifica las estaciones donde se cruzan 3 o más líneas.

### Motor de inferencia

* **Encadenamiento hacia adelante** con evaluación **semi-ingenua**: se aplican las reglas hasta el punto fijo
  (cuando ya no se deduce nada nuevo). De 149 hechos declarados y 17 reglas se deducen unos 3.200 hechos.
* **Negación por falla** (`no(...)`) con **estratificación**: si una regla depende de la negación de otra,
  esta se evalúa antes. Las bases contradictorias (no estratificables) se rechazan con un error.
* **Razonamiento no monótono**: al declarar `cerrada(x)` se descartan las conclusiones previas y se re-infiere.
* **Facilidad de explicación**: cada hecho deducido guarda la regla y las premisas que lo produjeron
  (`--explicar`).

## 5. Búsqueda

**Estado** = (estación actual, línea en la que se viaja). La línea forma parte del estado porque cambiar de
línea cuesta tiempo. Los sucesores y sus costos se toman de lo que el motor dedujo (`conexion_activa`,
`costo_transbordo`).

| Algoritmo | Tipo | Función de evaluación | ¿Óptimo? |
|---|---|---|---|
| Amplitud (BFS) | No informada | orden FIFO | Sí, en número de paradas |
| Costo uniforme | No informada | g(n) | Sí |
| Voraz | Informada | h(n) | No |
| **A\*** | Informada | f(n) = g(n) + h(n) | **Sí** (h admisible) |

**Heurística:** h(n) = distancia en línea recta (Haversine) desde la estación hasta el destino ÷ la
velocidad del tramo más rápido de la red (calculada desde la base, ≈ 18,7 km/h). Ningún recorrido real puede
ser más corto que la línea recta ni más rápido que el tramo más rápido, así que h **nunca sobreestima**:
es admisible y consistente (se verifica en las pruebas). Por eso A\* da siempre la misma respuesta que Costo
uniforme expandiendo menos nodos.

## 6. Alcance y supuestos

* Modelo académico simplificado de las líneas troncales 1, 2 y 3 del Megabús y del Megacable. El orden de las
  estaciones se tomó de información pública del sistema; **las coordenadas son aproximadas y los tiempos son
  estimados** (≈ 22 km/h de velocidad comercial más 0,5 min por parada; Megacable ≈ 18 km/h).
* No se modelan rutas alimentadoras, frecuencias ni horarios.
* Para ajustar el modelo basta con editar `megabus.kb` (agregar estaciones, tramos o reglas): el código Python
  no cambia, porque el conocimiento está separado del motor de inferencia.

## 7. Estructura del proyecto

```
megabus-ia/
├── main.py                       # Interfaz (CLI y menú interactivo)
├── megabus/
│   ├── motor_logico.py           # Analizador + motor de inferencia + explicaciones
│   ├── red.py                    # Construye la red consultando la base de conocimiento
│   ├── busqueda.py               # BFS, Costo uniforme, Voraz y A*
│   └── conocimiento/
│       └── megabus.kb            # Base de conocimiento (hechos y reglas)
├── tests/
│   ├── test_motor_logico.py
│   └── test_rutas.py
└── docs/
    └── Pruebas_Megabus_IA.pdf    # Documento de pruebas
```

## Referencias

* Benítez, R. (2014). *Inteligencia artificial avanzada*. Barcelona: Editorial UOC. Caps. 2, 3 y 9.
* Russell, S. y Norvig, P. (2021). *Artificial Intelligence: A Modern Approach* (4.ª ed.). Pearson.
* Megabús S.A. Información pública del sistema: https://megabus.gov.co
