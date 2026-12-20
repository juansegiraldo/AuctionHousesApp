# Auditoría del esquema de datos: ¿puede escalar a una app del mercado del arte en general?

Fecha: 2026-12-20. Revisado: el esquema de Supabase (`supabase/migrations/0001_auction.sql` y la base
real), la función `auction-ingest`, el modelo de los scrapers (`scraping/common/models.py`), Silver,
el maestro de artistas (`pipelines/config/artists/`), las tasas de cambio y la capa semántica.

El diagrama del modelo propuesto está en [AUDITORIA_ESQUEMA_DIAGRAMA.html](AUDITORIA_ESQUEMA_DIAGRAMA.html).

---

## Veredicto en cinco líneas

1. **Lo que hay hoy es un buen archivo, no una base de datos de mercado.** Guarda muy bien "lo que
   dijo cada web", pero no organiza el mundo del arte en piezas (casas, subastas, obras, artistas, ventas).
2. **El volumen no es el problema.** Con un plan de pago de Supabase caben sin esfuerzo diez años de
   mercado mundial. El plan gratuito actual, en cambio, se llena con unas 2,9 veces lo que hay hoy.
3. **El problema es la estructura.** Hay cinco decisiones de diseño que funcionan con 5 casas y
   90.000 lotes y que se rompen con 200 casas y millones de lotes (sección 3, hallazgos críticos).
4. **La más importante: no existe la "obra" como algo distinto del "lote".** Sin eso no se puede
   seguir una obra que se vende varias veces, que es la base de cualquier análisis serio de mercado.
5. **No hay que tirar nada.** El archivo actual (`raw_lots`) es justo lo que se necesita como
   cimiento. Lo que falta es construir encima una capa ordenada, y se puede hacer por fases.

---

## 1. Qué hay hoy, en lenguaje llano

Piénsalo como una biblioteca:

- **`auction.raw_lots` (Supabase)** es el **archivo de fotocopias**. Cada vez que el scraper lee la
  ficha de un lote, guarda una fotocopia entera (un bloque JSON). Si la ficha cambia, guarda otra
  fotocopia; nunca tira ni corrige las anteriores. Hoy: **92.706 fotocopias de 90.468 lotes, 173 MB**.
- **`auction.runs` y `auction.rejects`** son el **libro de registro**: qué se cargó, cuándo, y qué
  se descartó.
- **Silver y Gold (ficheros en el disco local)** son los **resúmenes que se hacen a mano cada vez**:
  Python relee todas las fotocopias y vuelve a escribir los resúmenes desde cero.
- **El maestro de artistas (ficheros YAML en git)** es el **fichero de fichas de autor**, 3.632 fichas
  escritas y revisadas a mano.
- **La app** es un **folleto impreso**: lleva todo calculado de antemano y el teléfono descarga los
  datos enteros (`lots.json`, unos 7 MB).

| Pieza | Dónde vive | Tamaño hoy | Para qué sirve |
|---|---|---|---|
| `raw_lots` | Supabase | 92.706 versiones, 173 MB | Copia fiel e intocable de lo scrapeado |
| `runs`, `rejects` | Supabase | 8 corridas | Trazabilidad |
| Silver (`lots.jsonl`) | Disco local | ~90.000 lotes | Lotes limpios y sin duplicados |
| Gold (`agg_*.jsonl`) | Disco local | Varias decenas de ficheros | Cifras para la app |
| Maestro de artistas | Git (YAML) | 3.632 artistas | Identidad y país de cada autor |
| Tasas de cambio | Git (YAML) | 3 monedas, mensual | Pasar todo a EUR/USD |
| App | Ficheros estáticos | `lots.json` ~7 MB | Lo que se ve en el teléfono |

Medido en la base real hoy:

| Casa | Versiones | Lotes distintos |
|---|---|---|
| Durán | 51.788 | 51.788 |
| Zorrilla | 13.785 | 11.168 |
| Morton | 12.928 | 12.928 |
| Bogotá | 10.548 | 10.548 |
| Lefebre | 4.127 | 4.036 |

Cada versión ocupa de media **~1,9 KB** en disco (contando el índice). Lo que más pesa dentro de cada
lote es la descripción, seguida de las URL (del lote, de la subasta y de la imagen).

---

## 2. Lo que está bien y hay que conservar

Esto no es cortesía: son decisiones que muchos proyectos más grandes no tienen y que cuestan caro
añadir después.

- **El archivo es de solo inserción** (un mecanismo de la base rechaza borrar o modificar). Si un día
  un scraper estropea datos, lo bueno anterior sigue ahí. Para un producto de mercado, esto es oro:
  permite demostrar de dónde sale cada cifra.
- **Versiones por contenido**: re-scrapear lo mismo no duplica nada; solo se guarda lo que cambió.
- **Detector de degradación**: si un re-scrape trae menos datos que el anterior, la cadena se para.
- **Separación entre "dato crudo" y "dato interpretado"**: el país del artista nunca se inventa, la
  conversión de moneda devuelve "desconocido" en vez de un valor falso, los avisos viajan como datos.
- **Precios como números enteros en la moneda original**, con la conversión aparte y por mes.
- **Países en código ISO** (CO, ES, MX) y no en texto libre.
- **Tipos de autoría** (autor, escuela, taller, atribuido, copia...) ya distinguidos.
- **El acceso a la base pasa por una sola puerta** con token, y el esquema no está expuesto.

Todo esto debe sobrevivir a cualquier rediseño.

---

## 3. Hallazgos

Ordenados por gravedad pensando en el objetivo "app del mercado del arte en general".

### Críticos (bloquean el salto de escala)

**C1. No hay entidades: cada lote lleva todo dentro, repetido.**
Hoy la casa, la subasta y el artista no existen como "cosas" propias: son texto copiado dentro de
cada lote. El nombre y la URL de una subasta de 400 lotes se repiten 400 veces (en la base, solo las
URL de subasta ocupan 7 MB). Con 5 casas se tolera; con 200 casas, preguntas tan normales como
"todas las ventas de Botero en todas las casas" obligan a leer millones de fotocopias enteras.
*Qué haría:* tablas propias para casas, subastas, lotes, artistas y resultados, enlazadas entre sí.
El archivo `raw_lots` se queda tal cual como fuente.

**C2. No existe la "obra", solo el "lote".**
Un lote es *una aparición* de una obra en *una* subasta. La misma obra puede aparecer en 2019 en
Bogotá, no venderse, y volver en 2024 en Morton. Hoy son dos lotes sin relación. Sin la obra como
pieza propia no se pueden hacer:
- ventas repetidas ("compró a X, revendió a Y"),
- índices de precios por artista que comparen la misma obra en el tiempo,
- detección de obras que "dan vueltas" sin venderse,
- una ficha de obra con su historial de procedencia.

Es exactamente lo que diferencia una app de *resultados de subastas* de una app de *mercado del arte*.
*Qué haría:* una tabla de obras y una de enlace lote ↔ obra. El enlace se puede proponer
automáticamente (mismo artista, mismo título, medidas parecidas, imagen similar) y confirmar a mano,
igual que ya se hace con el maestro de artistas.

**C3. La identidad de un lote es su URL, y las URL no son fiables.**
La clave de todo es `casa + lot_url`. El propio repo documenta por qué eso es frágil:
- Zorrilla despublica sus lotes después de cada venta (hubo que ir a LiveAuctioneers).
- En Lefebre hay que conservar a propósito una doble barra en la URL, porque "arreglarla"
  duplicaría todos los lotes.
- Los lotes del Excel de Lefebre no tienen URL y usan una inventada (`excel://`).
- Al escalar aparecen los **agregadores** (LiveAuctioneers, Invaluable, Bidsquare): el mismo lote
  sale en la web de la casa y en el agregador con dos URL distintas y **se contaría dos veces**.

*Qué haría:* un identificador interno propio para cada lote, y una tabla aparte con "en qué fuentes
aparece y con qué URL". La URL pasa a ser un dato del lote, no su identidad.

**C4. El precio no dice qué precio es.**
Cada lote tiene un único número `price_sold`. Pero en el mercado del arte hay al menos dos precios:
- **Martillo**: lo que se adjudicó en sala.
- **Con prima del comprador**: martillo + comisión (habitualmente un 20–27 % más).

Las casas grandes internacionales publican el precio con prima; las del dataset actual publican el
martillo, y Zorrilla llega ya transformado por LiveAuctioneers. Hoy eso se sabe "porque está
documentado en un README", no porque esté en el dato. Mezclar casas así infla unas frente a otras
sin que nadie lo note.
Además, el estado de venta es texto en español (`VENDIDO`, `NO VENDIDO`) y no contempla casos
comunes en el mercado general: retirado, vendido después de la subasta, venta privada, próxima.
*Qué haría:* en cada resultado, `tipo_de_precio` (martillo / con prima), el porcentaje de prima si
se conoce, y un estado de una lista cerrada.

**C5. El maestro de artistas es un fichero escrito a mano y no tiene identificadores externos.**
3.632 fichas en YAML revisadas a mano es excelente para 5 casas. El mercado general tiene
**cientos de miles de artistas**. Además:
- El identificador se fabrica con el nombre (`a_rojas`, `abel_cuerda`). Dos personas con el mismo
  nombre (el repo ya cita el caso "Francisco Toledo") chocan.
- No guarda el identificador de Wikidata ni de ULAN (el registro de artistas del Getty) como campo:
  la referencia está dentro de un texto de notas.
- Cada lote admite **un solo artista**. Dúos, colectivos, "grabado de X según Y" o "atribuido a X"
  no tienen sitio (el repo ya tuvo que quitar fechas a dúos por eso).

*Qué haría:* llevar los artistas a la base, con columnas para los identificadores externos
(Wikidata, ULAN), una tabla de nombres alternativos, y una tabla de enlace lote ↔ artista que
admita varios artistas por lote, cada uno con su papel y su tipo de atribución. Los YAML pueden
seguir siendo la forma de revisar, pero la base es la que manda.

### Importantes (se notan a partir de unos cientos de miles de lotes)

**I1. Las fechas son texto, cada casa en su formato.** `"Julio 2014"`, `"2024-06-07T19:00"`,
fechas que solo están en el nombre de la subasta, y un año 2107 que es una errata. Hoy el pipeline
lo resuelve cada vez con reglas en español. Con casas en inglés, francés o chino eso no aguanta.
*Qué haría:* convertir la fecha una sola vez al cargar, guardarla como fecha real con su zona
horaria, y anotar su precisión (día, mes, solo año, inferida).

**I2. Medidas y técnica son texto libre.** No se puede preguntar "óleos de más de un metro" ni
"precio por cm²", dos filtros básicos en el mercado del arte. La categoría (pintura, grabado...) solo
existe en un fichero aparte de enriquecimiento.
*Qué haría:* alto, ancho y fondo en centímetros como números, técnica normalizada a una lista, y la
categoría como columna del lote.

**I3. Solo hay tres monedas además del euro, con tasa mensual y actualización manual.** EUR, USD,
COP y MXN. El mercado general necesita como mínimo GBP, CHF, HKD y CNY, y las ventas grandes se
convierten con la tasa del día, no la media del mes.
*Qué haría:* una tabla de tasas diarias en la base, alimentada automáticamente, manteniendo la regla
actual de "si no hay tasa, se dice, no se inventa".

**I4. Las imágenes son solo un enlace a la web de la casa.** Cuando la casa despublica, la imagen
desaparece (ya pasó con Zorrilla). En una app de arte la imagen es la mitad del producto.
*Qué haría:* decidir una política de archivo de imágenes (y su aspecto legal de derechos) antes de
escalar, porque recuperarlas después ya no es posible.

**I5. Faltan índices en la base.** Un índice es como el índice alfabético de un libro: sin él hay
que leer todo para encontrar algo. Dos de las operaciones de carga (`missing` y `degraded`) buscan
por columnas que no tienen índice, y hoy recorren las 92.000 filas en cada corrida. Con millones de
filas, cada carga tardaría minutos en vez de segundos.
*Qué haría:* añadir dos índices (por `house_slug + content_hash` y por `first_run_id`). Es un
cambio pequeño, sin riesgo, que se prueba primero en `auction_des`.

**I6. La app descarga todos los datos en el teléfono.** `lots.json` pesa ~7 MB con 90.000 lotes.
Con un millón serían ~80 MB; con diez millones, imposible. Eso es inherente a una app estática.
*Qué haría:* cuando se dé el salto, que la app pregunte a la base solo lo que muestra (buscar un
artista, una página de resultados). El propio CLAUDE.md ya dejó escrito que las tablas tipadas se
añadirían "cuando la app lea en vivo": este objetivo es justo ese momento.

**I7. Cada corrida rehace todo desde cero.** Silver y Gold se reconstruyen enteros releyendo todo
Bronze. Con 90.000 lotes son minutos; con millones serían horas por cada pequeño cambio.
*Qué haría:* procesar solo lo nuevo o cambiado (la base ya sabe qué versiones entraron en cada
corrida, así que la pieza está casi hecha).

### Menores (conviene corregirlos, pero no bloquean)

**M1. El modelo del scraper pone pesos colombianos y "Bogota Auctions" por defecto.** Si alguien
añade una casa nueva y se le olvida indicar la moneda, sus precios entran como COP sin ningún aviso.
Con 5 casas se revisa a ojo; con 200, alguna fallará. *Qué haría:* quitar esos valores por defecto
para que olvidarlos dé un error en vez de un dato falso.

**M2. La base comparte el plan gratuito con otros datos personales, sin copias de seguridad y con
pausa automática tras 7 días sin uso.** Válido para un prototipo, no para un producto. *Qué haría:*
proyecto propio en plan de pago (incluye copias diarias).

**M3. Seguridad pensada para un solo usuario.** Hay un token de carga y nada más. Una app con cuentas
(coleccionistas, alertas, favoritos) necesita usuarios y reglas de acceso por fila. No es urgente,
pero conviene diseñarlo junto con las tablas nuevas.

**M4. La capa semántica no se ejecuta.** Las definiciones de métricas (`semantic_layer/`) son
documentación que se puede desalinear del código, y ya pasó dos veces. Con más gente trabajando,
pasará más. *Qué haría:* que las métricas se calculen desde la base con esas mismas definiciones,
o un test que compare ambas.

**M5. Valores de datos en español** (`VENDIDO`, `escuela`, `taller`). Como códigos internos están
bien; para un público internacional hacen falta códigos neutros y la etiqueta traducida aparte.

**M6. Fuera del esquema, pero inseparable de la escala:** a 200 casas, los términos de uso de cada
web y de los agregadores, y la licencia de los datos y las imágenes, pasan a ser un riesgo del
negocio. Conviene revisarlo antes, no después.

---

## 4. Números de capacidad

| Escenario | Lotes | Espacio aprox. en la base | ¿Cabe? |
|---|---|---|---|
| Hoy | ~92.700 versiones | 173 MB (base total 200 MB) | Sí |
| Límite del plan gratuito | ~265.000 versiones | 500 MB | Es el techo: ~2,9 veces lo de hoy |
| 100 casas latinoamericanas y españolas, 10 años | ~1–2 millones | ~2–4 GB | Plan de pago básico |
| Mercado mundial de arte, 10 años | ~5–10 millones | ~10–20 GB (+ tablas ordenadas, ×2) | Plan de pago, coste moderado |

Supuestos: ~1,9 KB por versión (medido hoy) y, como orden de magnitud, que en el mundo se
subastan del orden de cientos de miles a un millón de lotes de arte al año. Las tablas ordenadas
que propongo ocupan aproximadamente lo mismo otra vez. Las imágenes, si se archivan, van aparte
(almacenamiento de ficheros) y serían el gasto mayor.

Conclusión: **el tamaño es un problema de presupuesto pequeño, no de arquitectura.** Lo que no
escala es la forma de los datos y que todo se rehaga y se descargue entero.

---

## 5. Modelo propuesto

Diagrama: [AUDITORIA_ESQUEMA_DIAGRAMA.html](AUDITORIA_ESQUEMA_DIAGRAMA.html).

La idea es poner una capa ordenada **encima** del archivo actual, sin tocarlo. Python sigue haciendo
la limpieza (todas las reglas que ya existen siguen valiendo); lo que cambia es dónde deja el
resultado.

| Tabla | Una fila es... | Campos clave | Resuelve |
|---|---|---|---|
| `raw_lots` (ya existe) | una versión scrapeada | sin cambios | Archivo intocable |
| `casas` | una casa de subastas | país, ciudad, moneda, prima habitual | C1, M1 |
| `fuentes` | un sitio de donde se lee | web propia, agregador, Excel | C3 |
| `subastas` | un evento de venta | casa, fecha real, zona horaria, precisión | C1, I1 |
| `lotes` | una aparición de una obra en una subasta | id interno, número, título, medidas en cm, técnica, categoría | C1, I2 |
| `lote_fuentes` | "este lote aparece aquí" | fuente, URL, versión de `raw_lots` | C3 |
| `resultados` | el desenlace de un lote | estado (lista cerrada), precio, tipo de precio, prima, moneda | C4 |
| `obras` | una obra física | título normalizado, año, medidas | C2 |
| `lote_obra` | "este lote es esta obra" | confianza, quién lo confirmó | C2 |
| `artistas` | una persona o colectivo | Wikidata, ULAN, país de nacimiento, años | C5 |
| `artista_nombres` | un alias | nombre tal como lo escribe una casa | C5 |
| `lote_artistas` | "este artista participa en este lote" | papel, tipo de atribución | C5 |
| `tasas_cambio` | una moneda en un día | fecha, tasa a EUR, fuente | I3 |
| `imagenes` | una imagen archivada | lote, ruta en almacenamiento, licencia | I4 |

---

## 6. Hoja de ruta sugerida

**Fase 0 — Ahora, barato y sin riesgo (no cambia nada de lo que ve la app)**
- Añadir los dos índices de la sección I5 (primero en `auction_des`).
- Quitar los valores por defecto de moneda y casa del modelo del scraper (M1).
- Añadir a cada casa en `registry.json` su tipo de precio publicado (martillo / con prima) y llevarlo
  a Silver como campo de cada lote (C4, versión mínima).
- Estado de venta como lista cerrada en Silver.

**Fase 1 — Base de datos propia y tablas ordenadas**
- Proyecto de Supabase propio en plan de pago (M2).
- Crear `casas`, `subastas`, `lotes`, `lote_fuentes`, `resultados`, alimentadas desde Silver.
  La app todavía puede seguir siendo estática.

**Fase 2 — Artistas en la base**
- Pasar el maestro a `artistas` + `artista_nombres` con Wikidata/ULAN como columnas.
- `lote_artistas` con varios artistas por lote.

**Fase 3 — Obras y app en vivo**
- `obras` + `lote_obra`, con propuestas automáticas y revisión humana.
- La app consulta la base en vez de descargar todo (I6). Aquí entran usuarios y permisos (M3).

**Fase 4 — Mercado global**
- Tasas diarias y más monedas (I3), archivo de imágenes (I4), procesamiento incremental (I7),
  fechas multilingües (I1).

---

## 7. Lo que no recomiendo hacer todavía

- **No cambiar de base de datos.** Postgres (lo que hay debajo de Supabase) aguanta sin problema
  decenas de millones de lotes. Cambiar a otra tecnología no resuelve ninguno de los hallazgos.
- **No reescribir el pipeline.** Las reglas de limpieza (autoría, países, monedas por mes, los
  filtros de objetos que no son artistas) son el activo más valioso del proyecto. Se reutilizan;
  solo cambia el destino.
- **No tocar `raw_lots`.** Es el cimiento. Todo lo nuevo se construye a partir de él.
- **No construir la fase 3 antes que la 1.** Sin casas, subastas y lotes ordenados, enlazar obras
  sería adivinar.
