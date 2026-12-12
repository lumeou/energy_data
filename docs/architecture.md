# Arquitectura

**Estado:** arquitectura actual del MVP experimental. Para decisiones
registradas, consultar el [índice ADR](decisions/README.md); para pendientes,
consultar la [hoja de ruta](project/roadmap.md).

## Alcance y límites

Energy Data convierte datos de un suministro eléctrico en una representación
normalizada para entidades, estadísticas y estimaciones de coste en Home
Assistant. Datadis es el primer adaptador y actualmente usa una API privada no
documentada. La frontera de proveedor no implica que existan otros adaptadores
ni que todos los campos de Datadis estén disponibles. El objetivo del producto
se divide en adquisición/exposición de datos y cálculo económico independiente
del proveedor; véase
[ADR-PROD-02](decisions/ADR-PROD-02-data-and-economics.md).

Fuera de alcance: lectura eléctrica en tiempo real, modificación de contratos,
importación de facturas, tarjeta Lovelace propia y dependencia obligatoria de
`energy_periods`. Los cálculos son estimaciones derivadas de datos y entradas
tarifarias seleccionadas.

## Separación de responsabilidades

### Adquisición y exposición

Los adaptadores autentican y consultan sus fuentes, normalizan las lecturas
eléctricas y conservan la calidad y el tiempo de cada dato. La integración
persiste el histórico local por suministro y lo expone mediante entidades y
estadísticas de Home Assistant. Datadis es el único adaptador implementado en
la actualidad. La fábrica de `api/provider.py` es la frontera común usada por
setup y Config Flow; el coordinador recibe el contrato de proveedor, usa errores
neutrales y consulta al proveedor el límite histórico. El adaptador Datadis
normaliza sus etiquetas de calidad a `measured`, `estimated` o `unknown`.
Los Stores anteriores que contenían `obtain_method` se migran al leerlos.

`Supply` mantiene `distributor_code` y `point_type` como contexto requerido
para enrutar las peticiones del adaptador Datadis. El coordinador solo usa la
identidad CUPS y pasa el objeto sin interpretar ese contexto. Estos campos no
demuestran que otros proveedores necesiten los mismos datos; al añadir una
fuente distinta habrá que revisar el límite en vez de asumir equivalencia.
`tariff_period` queda como anotación opcional de origen en lecturas y demanda;
los cálculos no la interpretan, y un adaptador puede dejarla vacía si no
dispone de ese dato.
Datadis sigue siendo el único adaptador real: la fachada reduce el acoplamiento
actual, pero no afirma que exista otro proveedor compatible (véase
[ADR-ARCH-01](decisions/ADR-ARCH-01-provider-facade.md)).

El alcance histórico requerido es todo el histórico almacenado localmente y el
máximo backfill que permita cada proveedor. Los límites de una fuente no se
presentan como cobertura ilimitada; los huecos, datos estimados y tiempos no
resueltos siguen siendo explícitos.

### Cálculo económico

El dominio económico consume las lecturas normalizadas de consumo/excedentes y
los valores históricos de los sensores seleccionados. No conoce proveedores
ni realiza llamadas de red. Una tarifa en Energy Data es una colección de
sensores asignados a sus conceptos (por ejemplo, energía, potencia, impuestos
y excedentes); el usuario puede configurar varias y obtener un cálculo
independiente para cada una. Los perfiles adicionales tienen su propia lista
de cargos adicionales; el perfil principal conserva las opciones y las
identidades tarifarias anteriores.

Energy Data consume los valores según la granularidad del concepto: por
ejemplo, precio de energía por hora y cargos diarios por día. La fuente de
sensores proporciona los valores y su evolución temporal, incluidos los
cambios futuros que gestione. Energy Data no define tarifas, precios ni un
calendario de vigencias propio. `energy_periods` puede ser esa fuente, pero no
es obligatorio ni se detecta específicamente.

**Estado actual:** la base está separada en `api/` y `costs/`, con coordinación
en `coordinator.py`; no se necesita una reestructuración masiva. La fachada
pequeña de captura de ARC-06 está implementada, pero Datadis sigue siendo el
único adaptador real. TAR-06 permite perfiles nombrados, calcula cada uno
desde una consulta común al histórico de Recorder y expone entidades mensuales
independientes. Falta calcular y exponer la serie económica completa para todo
el histórico. Las tareas pendientes están en
[el roadmap](project/roadmap.md).

## Componentes y responsabilidades

| Componente | Responsabilidad |
|---|---|
| `__init__.py` | Construye el proveedor por la fábrica, crea el contexto de suministro y el coordinador, traduce errores neutrales de autenticación/conexión y carga plataformas. |
| `config_flow.py` | Gestiona credenciales y selección de suministro del proveedor actual mediante la fachada, reautenticación y opciones tarifarias/CNMC por entrada. |
| `api/provider.py` | Define el contrato tipado de proveedor y la fábrica actual en términos de suministros, contratos, lecturas, demanda máxima y errores neutrales. |
| `api/datadis/` | Aísla autenticación, HTTP, validación de respuesta, excepciones, límites históricos y normalización de calidad Datadis. Es experimental y no se toma como contrato oficial. |
| `api/cnmc/` | Cliente y modelos de la simulación PVPC externa; se usa solo mediante la acción de usuario con la opción habilitada. |
| `models.py` | Modelos inmutables independientes de Home Assistant; conservan calidad normalizada, timestamps no resueltos y el mínimo contexto de enrutamiento necesario para el proveedor actual. |
| `coordinator.py` | Orquesta actualizaciones, persistencia, estado de cobertura, publicación de estadísticas y ejecución de reproceso/simulación solicitados; la acción CNMC determina los meses elegibles con potencia FV y fecha de instalación configuradas por el usuario. |
| `costs/history.py` | Consulta estadísticas horarias de Recorder y calcula los resúmenes/proyecciones actuales con cobertura explícita. |
| `costs/calculator.py` | Cálculo horario puro, componentes tarifarios, reglas de impuestos y propagación explícita de entradas faltantes. |
| `costs/extra_charges.py`, `costs/tariff_profiles.py`, `costs/projection.py` | Validación de cargos y perfiles configurables y proyección del mes natural. |
| `sensor.py`, `button.py` | Adaptan los datos del coordinador a entidades HA; no realizan peticiones HTTP. |

## Flujos de datos

```mermaid
flowchart LR
    U[Usuario / Config Flow] --> E[Config Entry por suministro]
    E --> C[Coordinator]
    C --> P[Provider client]
    P --> M[Modelos normalizados]
    M --> S[HA Store por entrada]
    M --> R[Estadísticas externas de Recorder]
    R --> H[Histórico de entradas tarifarias]
    H --> K[Cálculo económico puro]
    K --> C
    C --> X[Sensores y botones HA]
    X -->|opt-in + botón explícito| N[Cliente de simulación CNMC]
```

El flujo representa las fronteras actuales. El backfill desde otros
proveedores y la exposición de series completas de costes siguen pendientes;
los perfiles tarifarios múltiples ya están implementados.

### Configuración por suministro

Una Config Entry representa un CUPS; se pueden crear varias entradas sin
mezclar datos. Las credenciales y el CUPS necesarios para peticiones Datadis
permanecen en el almacenamiento local de Config Entry. La identidad técnica
del dispositivo/estadística usa un hash para no exponer el CUPS en el ID. La
política de estabilidad y migración está en
[ADR-HA-01](decisions/ADR-HA-01-entity-identity.md).

### Sincronización y persistencia

`DataUpdateCoordinator` ejecuta la sincronización periódica y comparte el
resultado entre entidades. La integración usa el `Store` nativo de Home
Assistant para guardar datos normalizados por entrada; no almacena respuestas
crudas, usuario/contraseña ni tokens en el histórico de proveedor.
Al restaurar lecturas, los timestamps ISO se convierten a la zona horaria actual
de Home Assistant y la coherencia con la etiqueta de origen se compara por
instante UTC, evitando falsos desacuerdos durante la hora repetida de DST.

Contratos, consumo y demanda máxima tienen progreso independiente. Cada
respuesta exitosa se combina de forma idempotente y se persiste antes de
solicitar el recurso siguiente. Cada cursor se actualiza solo al completar esa
petición; al retomar se aplica un solapamiento de tres días para corregir datos
recientes. Si una petición es rechazada, no hay respuesta parcial que reanudar
y el cursor de ese recurso no avanza. Como consumo se solicita por mes en la
API observada, el solapamiento puede volver a solicitar el mes entero. Los
detalles de sincronización están en
[ADR-DATA-01](decisions/ADR-DATA-01-persistence-and-backfill.md).
Al eliminar una Config Entry, `async_remove_entry` borra su Store local de
lecturas; la limpieza es independiente para cada suministro.

Si existe un Store, el refresco inicial de Home Assistant restaura ese histórico
sin consultar al proveedor. Las consultas quedan para el ciclo diario o una
acción explícita de sincronización. Una Config Entry sin Store conserva su
carga inicial del proveedor; un Store parcial permite completar el setup y
reanudar posteriormente sin repetir automáticamente el recurso pendiente.

El botón **Forzar resincronización completa** repite explícitamente cada
recurso desde el inicio histórico que declara el proveedor. Cada respuesta
se mantiene en memoria hasta que terminan correctamente todas las consultas;
entonces se persisten juntas las cachés y cursores. Si falla alguna petición,
se conserva el estado anterior completo. Al completarse, se reconstruyen las
estadísticas de Recorder desde el histórico reemplazado. La acción no almacena
respuestas crudas ni se ejecuta automáticamente.

La frecuencia configurada es diaria. El inicio histórico observado se basa en
la referencia de la API privada, no en un límite confirmado por Datadis. Un
HTTP 429 se comunica como error; la integración no inventa un `Retry-After` ni
trata una respuesta rechazada como sincronizada. Durante una resincronización
completa fallida, si ya existe una instantánea válida, el coordinador conserva
sus datos y las entidades siguen disponibles; el control propaga el fallo como
error de acción. Los refrescos incrementales mantienen el tratamiento de error
normal del coordinador. Los botones se serializan con
`PARALLEL_UPDATES = 1`, mientras que los sensores coordinados declaran
`PARALLEL_UPDATES = 0`.

### Estadísticas y cálculo

Las lecturas medidas, con timestamp inequívoco y con valor presente se publican
como estadísticas externas independientes de consumo, exportación y
autoconsumo. Los valores ausentes no se convierten en cero; las estimadas y las
horas de inicio ambiguas o inexistentes se conservan en la historia local sin
forzar una estadística. Sus IDs son estables por suministro:
`energy_data:<supply_id>_consumption`, `_export` y `_self_consumption`. El
timestamp, la fecha local y la hora local representan el mismo inicio de
intervalo; la fecha/hora de Datadis se interpreta provisionalmente como inicio
porque la documentación disponible no define el extremo del endpoint privado.
Los costes horarios completos se publican como estadísticas acumulativas
independientes por perfil tarifario. Al
recalcular se limpia primero el intervalo correspondiente de Recorder para
evitar conservar puntos obsoletos cuando cambian precios o configuración.

El cálculo actual consulta medias horarias de todas las entidades seleccionadas
en Recorder en una sola operación compartida; no usa su estado actual como
sustituto histórico. Las reglas de costes se mantienen en módulos de dominio
sin peticiones de red. Se calculan resúmenes/proyecciones del mes actual para
cada perfil nombrado y sus cargos; un cero registrado es dato válido, pero un
valor requerido ausente deja cobertura incompleta. El módulo
`costs/history_series.py` agrupa los costes históricos horarios en filas
horarias, diarias o mensuales. La acción con respuesta
`energy_data.get_historical_costs` consulta esa serie desde Recorder, publica
el `statistic_id` por perfil y devuelve métricas y cobertura para tablas o
automatizaciones. Las fechas horarias son obligatorias; las granularidades
diaria y mensual consultan todo el histórico local por defecto. Un período
incompleto no presenta el subtotal de días completos como importe total. Véanse
[ADR-ECON-01](decisions/ADR-ECON-01-market-tariff-calculation.md),
[ADR-DATA-02](decisions/ADR-DATA-02-time-and-data-quality.md) y
[ADR-PROD-02](decisions/ADR-PROD-02-data-and-economics.md).

### Simulación externa

La simulación CNMC es independiente del cálculo de mercado configurado. El
usuario debe habilitarla por entrada y pulsar el botón; no se ejecuta durante
la sincronización. En cada ejecución el coordinador recorre los meses naturales
cerrados con curva medida horaria completa y un contrato fechado único que
cubra todo el mes y los recalcula explícitamente. Las estimaciones se guardan
en el Store y se importan en Recorder bajo una identidad
CNMC PVPC separada de `_tariff_cost`; un fallo de CNMC no sustituye los
resultados anteriores. El autoconsumo se configura por entrada y requiere
potencia FV positiva, fecha manual de instalación y lecturas horarias de
Datadis completas desde el mes aplicable. La fecha dentro de un mes hace que
ese mes se omita. Estas lecturas se han observado iguales a la energía
exportada, por lo que la simulación con autoconsumo puede ser inexacta. Una
curva incompleta, estimada o temporalmente ambigua no se convierte en una curva
de ceros. El contrato de servicio aún requiere validación externa; véase
[ADR-INT-02](decisions/ADR-INT-02-cnmc-opt-in.md).

## Identidad y compatibilidad

IDs de configuración, dispositivo, sensores y estadísticas son persistentes
para evitar que Home Assistant cree entidades o series nuevas por cambios de
nombres. No hay identidades publicadas todavía; una vez haya usuarios, cualquier
cambio requiere migración y documentación explícitas. Las versiones soportadas
y las APIs sensibles a versión se mantienen en [VERSIONS.md](../VERSIONS.md).

## Límites conocidos

- La API privada de Datadis puede cambiar, bloquearse o variar por distribuidora.
- Ventana histórica, cuotas, MFA, publicación de datos y términos no están
  confirmados oficialmente.
- La fecha/hora del endpoint privado de consumo se interpreta provisionalmente
  como inicio de intervalo; `00:00` inicia el día informado. Las horas de inicio
  DST ambiguas o inexistentes siguen sin resolverse y pueden reducir
  estadísticas o impedir una curva completa para CNMC.
- La lectura horaria de Recorder usa una API interna de Home Assistant y debe
  revalidarse al cambiar la versión mínima.
- La fórmula y la cobertura no convierten una estimación en una factura.

Los resultados y huecos validados de manera manual se registran en el
[registro de validación](project/validation-log.md), sin datos de cuenta.
