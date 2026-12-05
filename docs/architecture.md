# Arquitectura

**Estado:** arquitectura actual del MVP experimental. Para decisiones
registradas, consultar el [índice ADR](decisions/README.md); para pendientes,
consultar la [hoja de ruta](project/roadmap.md).

## Alcance y límites

Energy Data convierte datos de un suministro eléctrico en una representación
normalizada para entidades, estadísticas y estimaciones de coste en Home
Assistant. Datadis es el primer adaptador y actualmente usa una API privada no
documentada. La frontera de proveedor no implica que existan otros adaptadores
ni que todos los campos de Datadis estén disponibles.

Fuera de alcance: lectura eléctrica en tiempo real, modificación de contratos,
importación de facturas, comparación de ofertas libres y dependencia de
`energy_periods`. Los cálculos son estimaciones derivadas de datos y sensores
seleccionados.

## Componentes y responsabilidades

| Componente | Responsabilidad |
|---|---|
| `__init__.py` | Construye clientes con la sesión de Home Assistant, crea el coordinador, traduce errores de autenticación/conexión y carga plataformas. |
| `config_flow.py` | Autentica Datadis, deja elegir un suministro, gestiona reautenticación y ofrece opciones tarifarias/CNMC por entrada. |
| `api/provider.py` | Define el contrato tipado de proveedor en términos de suministros, contratos, lecturas y demanda máxima normalizados. |
| `api/datadis/` | Aísla autenticación, HTTP, validación de respuesta, excepciones y normalización de Datadis. Es experimental y no se toma como contrato oficial. |
| `api/cnmc/` | Cliente y modelos de la simulación PVPC externa; se usa solo mediante la acción de usuario con la opción habilitada. |
| `models.py` | Modelos inmutables independientes de Home Assistant; conservan atributos de calidad y timestamp no resuelto cuando corresponde. |
| `coordinator.py` | Orquesta actualizaciones, persistencia, estado de cobertura, publicación de estadísticas y ejecución de reproceso/simulación solicitados. |
| `costs/history.py` | Consulta estadísticas horarias de Recorder y calcula resúmenes/proyecciones que tienen en cuenta la cobertura. |
| `costs/calculator.py` | Cálculo horario puro, componentes tarifarios, reglas de impuestos y propagación explícita de entradas faltantes. |
| `costs/extra_charges.py`, `costs/projection.py` | Validación de cargos configurables y proyección del mes natural. |
| `sensor.py`, `button.py` | Adaptan los datos del coordinador a entidades HA; no realizan peticiones HTTP. |

## Flujos de datos

```mermaid
flowchart LR
    U[Usuario / Config Flow] --> E[Config Entry por suministro]
    E --> C[Coordinator]
    C --> P[Datadis provider client]
    P --> M[Modelos normalizados]
    M --> S[HA Store por entrada]
    M --> R[Estadísticas externas de Recorder]
    R --> H[Histórico de sensores tarifarios]
    H --> K[Cálculo puro de costes]
    K --> C
    C --> X[Sensores y botones HA]
    X -->|opt-in + botón explícito| N[Cliente de simulación CNMC]
```

### Configuración por suministro

Una Config Entry representa un CUPS; se pueden crear varias entradas sin
mezclar datos. Las credenciales y el CUPS necesarios para peticiones Datadis
permanecen en el almacenamiento local de Config Entry. La identidad técnica
del dispositivo/estadística usa un hash para no exponer el CUPS en el ID. La
política de estabilidad y migración está en [ADR 0008](decisions/0008-entity-identity.md).

### Sincronización y persistencia

`DataUpdateCoordinator` ejecuta la sincronización periódica y comparte el
resultado entre entidades. La integración usa el `Store` nativo de Home
Assistant para guardar datos normalizados por entrada; no almacena respuestas
crudas, usuario/contraseña ni tokens en el histórico de proveedor.

Contratos, consumo y demanda máxima tienen progreso independiente. Cada
respuesta exitosa se combina de forma idempotente y se persiste antes de
solicitar el recurso siguiente. Cada cursor se actualiza solo al completar esa
petición; al retomar se aplica un solapamiento de tres días para corregir datos
recientes. Si una petición es rechazada, no hay respuesta parcial que reanudar
y el cursor de ese recurso no avanza. Como consumo se solicita por mes en la
API observada, el solapamiento puede volver a solicitar el mes entero. Los
detalles de sincronización están en [ADR 0006](decisions/0006-persistence-and-backfill.md).
Al eliminar una Config Entry, `async_remove_entry` borra su Store local de
lecturas; la limpieza es independiente para cada suministro.

La frecuencia configurada es diaria. El inicio histórico observado se basa en
la referencia de la API privada, no en un límite confirmado por Datadis. Un
HTTP 429 se comunica como error; la integración no inventa un `Retry-After` ni
trata una respuesta rechazada como sincronizada.
El coordinador de Home Assistant registra solo la transición a error y la
recuperación. El botón de sincronización comprueba el resultado del refresco y
propaga el fallo como error de acción; los botones se serializan con
`PARALLEL_UPDATES = 1`, mientras que los sensores coordinados declaran
`PARALLEL_UPDATES = 0`.

### Estadísticas y cálculo

Las lecturas medidas y con timestamp inequívoco se publican como estadísticas
externas de consumo. Las estimadas no se mezclan en la serie medida. Las horas
locales ambiguas o no resueltas se conservan en la historia local, pero no se
fuerza su conversión en un instante.

El cálculo de mercado libre consulta medias horarias de las entidades
seleccionadas en Recorder; no usa su estado actual como sustituto histórico.
Las reglas de costes se mantienen en módulos de dominio sin peticiones de red.
Se calculan costes/proyecciones para días completos según los componentes
configurados; un cero registrado es dato válido, pero un valor ausente deja
cobertura incompleta. Véanse [ADR 0004](decisions/0004-market-tariff-calculation.md)
y [ADR 0007](decisions/0007-time-and-data-quality.md).

### Simulación externa

La simulación CNMC es independiente del cálculo de mercado configurado. El
usuario debe habilitarla por entrada y pulsar el botón; no se ejecuta durante
la sincronización. Una curva incompleta, estimada o temporalmente ambigua no se
convierte en una curva de ceros. El contrato de servicio aún requiere
validación externa; véase [ADR 0002](decisions/0002-cnmc-opt-in.md).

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
- El significado de ciertas etiquetas locales de medianoche no está resuelto;
  puede reducir estadísticas o impedir una curva completa para CNMC.
- La lectura horaria de Recorder usa una API interna de Home Assistant y debe
  revalidarse al cambiar la versión mínima.
- La fórmula y la cobertura no convierten una estimación en una factura.

Los resultados y huecos validados de manera manual se registran en el
[registro de validación](project/validation-log.md), sin datos de cuenta.
