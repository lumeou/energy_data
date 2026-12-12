# Hoja de ruta del proyecto

**Fuente de verdad del trabajo pendiente:** este documento.

**Última revisión:** 2026-12-12

Este roadmap reemplaza el borrador de alcance y ejecución. Describe el estado
observado del código, los gates de aceptación y el trabajo restante; no es una
promesa de compatibilidad con proveedores ni una especificación de factura.
Las decisiones aceptadas se registran en [decisions/](../decisions/README.md).
La evidencia de validaciones externas se conserva, saneada, en el
[registro de validación](validation-log.md).

## Estados

- **Hecho:** implementación y pruebas locales completadas según el alcance
  anotado; no implica verificación externa.
- **Listo:** se puede ejecutar ahora sin dependencia pendiente.
- **En curso:** existe una implementación parcial o faltan sub-tareas.
- **En espera:** requiere una prueba local controlada o información externa.
- **Esperando al usuario:** requiere una decisión explícita; no asumir una opción.
- **Bloqueado externo:** depende de un proveedor/servicio y no se debe reintentar
  hasta cumplir su gate.
- **Pendiente:** trabajo acordado que todavía no se ha completado.
- **Aplazado:** fuera del MVP actual.

Los gates de aceptación no se dan por cerrados solo porque exista código o
pruebas con mocks.

## Cola de ejecución

Esta es la secuencia operativa que se usa cuando el usuario dice «continúa» o
«siguiente tarea». Avanzar por el primer elemento **Listo** o **En curso**; no
elegir tareas al azar de las tablas temáticas posteriores. Un elemento
«Esperando al usuario» o «Bloqueado externo» no autoriza a hacer suposiciones
ni a iniciar una llamada externa. Las tareas locales de producto no dependen de
reanudar las validaciones live bloqueadas.

| Orden | ID | Estado | Tarea, salida y dependencia |
|---:|---|---|---|
| 1 | HIST-01 | Hecho | Exponer costes y métricas horarios, diarios y mensuales por perfil sobre el histórico local; cobertura explícita, acción con respuesta y estadísticas de Recorder. Depende de TAR-06. |
| 2 | LOCAL-HA-01 | Hecho | Auditar setup, sincronización inicial, unload/reload y persistencia incremental de una Config Entry con proveedores simulados. Una prueba de integración confirma que tras recargar se restaura el histórico, se omite la descarga de contratos y consumo/demanda solo consultan la ventana de corrección; sin llamadas reales a proveedores. Suite local: 282 pruebas, Ruff y mypy correctos. |
| 3 | LOCAL-HA-02 | Hecho | Añadir en los Controles del dispositivo un control explícito de resincronización completa del histórico soportado, sin almacenar respuestas crudas. Mantener diferenciados los controles existentes de sincronización incremental y reproceso local; la caché y los cursores se sustituyen juntos solo tras el éxito de todas las consultas, y se reconstruyen estadísticas al completar. Guías ES/EN advierten del volumen/riesgo de 429. Validado con proveedores simulados, sin tráfico live. |
| 4 | LOCAL-HA-03 | Hecho | Corregir el round-trip de timestamps en el pliegue DST: restaurar ISO offsets en la zona de Home Assistant y comparar etiquetas de origen por instante UTC. Regresión sintética Europe/Madrid, 25-10-2026 02:00 fold=1; sin llamadas live. |
| 5 | LOCAL-HA-04 | Hecho | Evitar peticiones a Datadis durante el arranque/reload cuando existe Store; servir la caché y reservar la consulta para el ciclo diario o sincronización explícita. Mantener carga inicial en entradas sin Store y exponer `last_synced` desconocido si la caché es parcial. Probado con caché completa/parcial y actualización manual; sin llamadas live. |
| 6 | LOCAL-HA-05 | Hecho | Si una resincronización completa falla con una caché previa válida, mantener disponibles las entidades con esa instantánea sin presentarla como sincronización completada; el control debe comunicar el error (incluido 429). Validado con proveedor simulado, sin tráfico live. |
| 7 | LOCAL-HA-06 | Hecho | Evitar que la ordenación de lecturas con hora local irresoluble (`None`) y lecturas con hora conocida lance `TypeError` al calcular costes, manteniendo el descarte de intervalos sin instante inequívoco. Cubierto con lecturas sintéticas mezcladas; sin llamadas live. |
| 8 | LOCAL-HA-07 | Hecho | Importar estadísticas horarias de exportación y autoconsumo en Recorder usando solo valores presentes de lecturas medidas y con instante inequívoco; IDs estables por suministro y reproceso local. Probado con Recorder y proveedores simulados, sin tráfico live. |
| 9 | GATE-DATADIS | Prueba inicial realizada | Una consulta de tres meses completó la descarga, confirmando consulta multimensual al menos para ese rango. La consulta de casi 24 meses y la configuración inicial en HA informaron límite/HTTP 429; no distinguen rate limit de un límite de rango ni confirman endpoint/cooldown. Evidencia temporal adicional de una muestra/suministro: las etiquetas web de fin `01:00`–`24:00` coinciden con la API, que representa el cierre `24:00` como `00:00` en la misma fecha. No confirma el máximo histórico, contratos, demanda máxima ni otras distribuidoras. No reintentar hasta actualizar y dejar pasar el cooldown; véase [registro de validación](validation-log.md). |
| 10 | GATE-CNMC | Repetición con export corregido completada; gate parcial | CNMC aceptó el export v3 de julio y completó la estimación. La comparación web/API de agosto y la regresión offline parser→CSV CNMC respaldan el mapeo temporal; esto no acredita paridad con factura, otros períodos, días DST ni límites/retención. Véase [registro de validación](validation-log.md). |

La cola contiene la ruta local prioritaria y los gates externos, no un
historial de tareas ya cerradas. LOCAL-HA-01 a LOCAL-HA-07 quedan completadas.
No iniciar una validación live por el mero hecho de avanzar en la cola.
HIST-01, ARC-06 y TAR-06 también están completadas.

## Revisión de Home Assistant Integration Quality Scale

Referencia consultada: [Quality Scale](https://contributors.home-assistant.io/core/quality-scale/)
y [reglas por nivel](https://contributors.home-assistant.io/core/quality-scale/rules/).
La escala define 20 reglas Bronze, 10 Silver, 21 Gold y 3 Platinum. Es una
referencia de calidad, no una certificación de esta integración personalizada.
La documentación oficial indica que un tier se declara en `manifest.json`, se
acompaña de `quality_scale.yaml` y debe superar la validación/revisión
correspondiente. La distribución inicial será HACS; no se añade ese metadata
ni se afirma un tier de Core mientras no se reconsidere ese objetivo.

Observaciones verificadas para el código actual:

- Ya existen Config Flow con `data_description`, `ConfigEntry.runtime_data`,
  IDs estables, `has_entity_name`, coordinador con actualización diaria,
  pruebas de setup/errores/reauth, traducciones ES/EN y documentación de
  instalación, configuración y retirada. La matriz de Config Flow alcanza
  100% de cobertura (QS-01).
- La estructura cubre varias reglas Bronze. Existe `coordinator.py`, pero no
  una clase base compartida en `entity.py`; evaluar esa regla de módulos
  comunes solo si se elige Core.
- Tras QS-03, la cobertura por módulo supera el 95%: 98.63% global, con un
  mínimo de 95.82% (`costs/history.py`) y 100% en `coordinator.py`. Se excluye
  `api/provider.py` del informe de ejecución porque solo declara un `Protocol`;
  el coordinador usa ese contrato y mypy valida la compatibilidad. Verificado
  con `uv run pytest -q --cov=custom_components.energy_data
  --cov-report=term-missing`, `uv run ruff check .` y
  `uv run mypy custom_components/energy_data`.
- `sensor.py` declara `PARALLEL_UPDATES = 0` porque toda lectura procede del
  coordinador; `button.py` limita a una acción a la vez para serializar
  sincronización, reproceso y simulación CNMC (QS-02).
- Los botones propagan errores de acción. La sincronización comprueba
  `last_update_success` porque `DataUpdateCoordinator.async_request_refresh`
  absorbe `UpdateFailed`; la implementación instalada registra una vez la
  pérdida y una vez la recuperación, verificado por prueba (QS-02).
- `manifest.json` aún tiene `codeowners: []` y URLs placeholder. El canal
  inicial HACS y el repositorio
  [lumeou/energy_data](https://github.com/lumeou/energy_data) están decididos,
  pero falta confirmar/crear el repositorio y completar sus metadatos antes de
  publicar; branding y CI pública quedan para esa preparación. El tier de Core
  está aplazado.
- No hay flujo `async_step_reconfigure` ni plataforma de diagnostics. Son
  criterios Gold a considerar antes de una publicación que busque ese nivel,
  no bloquean el MVP experimental actual.
- El cliente Datadis y CNMC usan dependencias asíncronas y reciben la sesión
  compartida de Home Assistant; la configuración actual de mypy pasa para el
  código de integración, pero no usa el conjunto completo de opciones `strict`
  exigido por Platinum.
- Las reglas de actions/conditions/triggers y discovery de dispositivos físicos
  no corresponden a funciones que ofrezca esta integración hoy. No se deben
  añadir funcionalidades solo para marcar esas casillas.

## Objetivo del producto y del MVP

Energy Data tiene dos objetivos de producto que comparten un modelo de datos,
pero mantienen responsabilidades separadas:

1. **Adquisición y exposición:** obtener datos eléctricos de proveedores
   mediante adaptadores, normalizarlos, conservarlos por suministro y
   exponerlos como entidades/estadísticas de Home Assistant. Datadis es el
   primer proveedor; la arquitectura debe permitir otros sin prometer soporte
   hasta que cada uno se implemente y valide.
2. **Cálculo económico:** estimar costes para cada perfil tarifario
   configurado, usando consumo/excedentes históricos y colecciones de sensores
   genéricos de Home Assistant. Las entidades proporcionan sus valores
   horarios, diarios u otras granularidades; Energy Data consume su histórico
   sin definir precios ni vigencias propios.

El MUST histórico se define como **todo lo almacenado localmente más el máximo
backfill que permita cada proveedor**. No implica recuperar datos que el
proveedor no entregue ni una ventana ilimitada. Los cálculos deben cubrir todo
ese período cuando existan datos eléctricos y tarifarios suficientes; los
huecos deben mostrarse como cobertura incompleta.

El producto debe exponer resultados por período mediante sensores/estadísticas
que sirvan para tablas y gráficas, incluyendo días, kWh, kWh/día, importe,
cent/kWh y €/día para las estimaciones comparables. Los resultados son
estimaciones, no importaciones ni reproducciones garantizadas de facturas
reales. La tarjeta Lovelace propia sigue fuera del MVP.

Una Config Entry por suministro, datos de calidad explícita y CNMC opt-in con
acción explícita siguen siendo restricciones del MVP. Véase
[ADR-PROD-02](../decisions/ADR-PROD-02-data-and-economics.md).

## Gates de aceptación del MVP

- [ ] Config Flow, reautenticación, opciones, entidades y botones funcionan
  bajo el mínimo declarado de Home Assistant; varias entradas permanecen
  aisladas.
- [ ] El catálogo de campos y las limitaciones de Datadis se describen con
  evidencia suficiente para cada distribuidora probada; los campos no
  verificados no se presentan como garantía.
- [ ] Sincronización incremental e idempotente, persistencia independiente por
  recurso, recuperación tras fallo y corrección por solapamiento están
  cubiertas con pruebas offline y una prueba real controlada.
- [ ] Las estadísticas no mezclan lecturas estimadas con medidas; DST y
  marcas horarias sin semántica confirmada permanecen explícitas.
- [ ] La tarifa configurada usa histórico horario, valida valores/unidades,
  maneja cargos adicionales dinámicos y tributos configurables, y muestra
  cobertura parcial ante huecos.
- [ ] Cada tarifa se define como una colección independiente de sensores
  genéricos; la estimación consume el histórico horario/diario de cada sensor
  según el concepto, sin definir un calendario tarifario propio.
- [ ] Importes y métricas se calculan y exponen para todo el histórico local y
  el backfill disponible del proveedor, aptos para gráficas/tablas y con
  cobertura explícita ante huecos.
- [ ] Los cálculos de coste, redondeo y bases fiscales están contrastados con
  ejemplos conocidos y se describen como estimaciones, no como una factura
  reconstruida.
- [ ] La simulación CNMC funciona con pruebas controladas autorizadas para
  meses históricos de consumo medido, su contrato y límites están
  suficientemente documentados, y ninguna llamada ocurre sin opt-in y acción
  del usuario. Autoconsumo y exportación siguen fuera de la petición hasta
  confirmar sus campos y semántica.
- [ ] Ruff, mypy y pruebas automatizadas pasan; CI no realiza tráfico real.
- [ ] Guías de usuario en español e inglés, arquitectura, guía de desarrollo,
  ADRs y compatibilidad reflejan el comportamiento real.

## Hoja de ruta y tareas

### 0. Arquitectura y estructura del proyecto

| ID | Estado | Trabajo y criterio de salida |
|---|---|---|
| ARC-01 | Hecho | Existe un `Protocol` y modelos normalizados iniciales para la frontera de proveedor; ARC-06 completó la construcción mediante fachada y el manejo neutral de errores/límites en setup, Config Flow y coordinador. |
| ARC-02 | Hecho | Registrar las decisiones materiales retrospectivas y mantener una plantilla/índice ADR; los detalles no confirmados quedan como preguntas abiertas, no como decisiones implícitas. |
| ARC-03 | Pendiente | Volver a revisar API Recorder y requisitos de Home Assistant al cambiar la versión mínima; validar explícitamente cualquier API interna usada. |
| ARC-04 | Aplazado | Añadir adaptadores adicionales después de seleccionar un proveedor y definir evidencia/contrato; la frontera debe permitirlos, pero no se afirma soporte antes de implementarlos. |
| ARC-05 | Hecho | Registrar adquisición/exposición y cálculo económico como objetivos separados, fijar el criterio de histórico y evaluar los paquetes existentes; véase [ADR-PROD-02](../decisions/ADR-PROD-02-data-and-economics.md). |
| ARC-06 | Hecho | Fachada pequeña implementada para selección/construcción, autenticación, errores y límite histórico. Setup y Config Flow usan la fábrica; el coordinador depende del contrato y errores neutrales. Datadis normaliza calidad de lecturas; el Store migra `obtain_method` legado al cargar. `Supply` conserva `distributor_code` y `point_type` como contexto de enrutamiento del adaptador, que el coordinador no interpreta. Verificado con proveedor simulado, pruebas del adaptador, Ruff y mypy; no se añadió framework ni segundo proveedor real. Véase [ADR-ARCH-01](../decisions/ADR-ARCH-01-provider-facade.md). |

### 1. Adaptadores y datos de proveedores

| ID | Estado | Trabajo y criterio de salida |
|---|---|---|
| DAT-01 | En curso | Terminar verificación real de cliente y normalización con una muestra controlada por distribuidora; actualmente solo una parte del flujo ha sido probada en vivo. |
| DAT-02 | Hecho | Persistir contratos, consumo y demanda máxima de forma independiente, con cursor por recurso, solapamiento de corrección de tres días e idempotencia; cobertura offline de fallos 429. |
| DAT-03 | Pendiente | Verificar el backfill completo y multimensual después de conocer la ventana y los límites reales. El solapamiento de tres días no evita volver a solicitar un mes completo cuando la API tiene granularidad mensual. |
| DAT-04 | En curso | Completar el inventario de señales útiles (consumo, excedentes, generación, autoconsumo, demanda máxima y contrato), documentar su disponibilidad y calidad, y habilitar solo las señales normalizadas con evidencia suficiente. Los datos de autoconsumo se conservan como observación de Datadis, pero no se usan en CNMC mientras su semántica y la del endpoint no estén confirmadas. |
| DAT-05 | Pendiente | Revisar el manejo de MFA y los escenarios de expiración/reauth con evidencia real; asegurar que los errores se muestran sin exponer secretos. |

### 2. Economía y estimaciones tarifarias

| ID | Estado | Trabajo y criterio de salida |
|---|---|---|
| TAR-01 | Hecho | Configurar precio horario, coste diario agregado de potencia, cargos diarios, impuestos, excedentes y cargos adicionales seleccionables como sensores genéricos; no depender de `energy_periods`. |
| TAR-02 | Hecho | Leer histórico horario de Recorder, validar unidades/estado/clase, modelar días locales de 23/25 horas y propagar huecos como cobertura incompleta. |
| TAR-03 | Hecho | Reprocesar estadísticas a partir de lecturas locales y cambios de precios sin llamar al proveedor; verificado con Recorder temporal y datos sintéticos. |
| TAR-04 | Hecho | La comparación con el ejemplo de factura compartido identificó una diferencia de un céntimo por redondeo de líneas. DEC-01 acepta conservar precisión interna y no imitar líneas que el modelo no representa ([ADR-ECON-03](../decisions/ADR-ECON-03-invoice-rounding.md)); no se conservan importes ni lecturas del ejemplo. |
| TAR-05 | Pendiente | Verificar sensores concretos de precio de excedentes y de tarifa seleccionados por usuarios; no inferir compatibilidad por nombre o integración de origen. |
| TAR-06 | Hecho | Añadir/editar/eliminar perfiles nombrados como colecciones de sensores genéricos; validar entradas y cargos por perfil, calcular cada uno con una consulta horaria compartida a Recorder y exponer sensores mensuales separados. El perfil principal conserva las identidades existentes y las opciones antiguas se interpretan como ese perfil. Uso típico: un perfil PVPC por suministro/zona y varias ofertas libres; perfiles PVPC adicionales solo son escenarios alternativos. No imponer tipo/unicidad ni implementar un calendario propio. Depende de ARC-06. |
| TAR-07 | Hecho | Los valores de una colección se consultan desde el histórico de las entidades seleccionadas; un cero registrado es dato válido y ausencia/cero en el sensor de un cargo adicional significa que no aplica ([ADR-ECON-02](../decisions/ADR-ECON-02-additional-charge-applicability.md)). La configuración actual de la colección se usa al reprocesar su histórico. |
| TAR-08 | Aplazado | No implementar un calendario de tarifas ni vigencias dentro de Energy Data; la entidad seleccionada proporciona el valor y su evolución histórica/futura. |

### 3. Entidades, estadísticas e histórico

| ID | Estado | Trabajo y criterio de salida |
|---|---|---|
| UX-01 | En curso | Revisar catálogo y traducciones de sensores/botones contra el contrato real de Datadis y el estado de cada cálculo. |
| UX-02 | Hecho | Identificadores derivados de forma opaca y estable; no hay IDs publicados todavía. Antes de una publicación, congelar las identidades y preparar migración para cualquier cambio posterior. |
| UX-03 | Hecho | Advertir que estadísticas de Datadis y una fuente local como Envoy pueden duplicar importación en el panel Energy; participación en el panel sigue siendo opcional. |
| UX-04 | Hecho | Cobertura offline de Config Flow, opciones y ciclo de vida; incluye errores de credenciales/conexión, recuperación, actualización de contraseña, retirada aislada por entrada y persistencia de cursores al recargar. `config_flow.py` tiene 100% de cobertura. La compatibilidad con el mínimo declarado sigue pendiente de verificación explícita. |
| UX-05 | Aplazado | Tarjeta Lovelace propia; usar sensores y tarjetas estándar para el MVP. |
| UX-06 | Pendiente | Decidir si hace falta una plataforma de diagnósticos; si se implementa, validar explícitamente que redacta CUPS, credenciales, tokens y respuestas. |
| HIST-01 | Hecho | Calcular y exponer por perfil historial horario, diario y mensual con días, kWh, kWh/día, importe, cent/kWh y €/día; cobertura explícita, respuesta para tablas/automatizaciones y estadísticas horarias de Recorder. Períodos incompletos no presentan un subtotal como total. Depende de TAR-06. Validado con la suite local. |

### 4. Integraciones y evidencia externa

| ID | Estado | Trabajo y criterio de salida |
|---|---|---|
| EXT-01 | En curso | Validar con Datadis autenticación, selección de suministro, endpoints y datos de contratos/consumo/potencia; registrar solo resultados saneados y no presentar la API privada como contrato oficial. Una comparación web/API confirma etiquetas de fin en una muestra: el adaptador las normaliza a inicio y conserva `source_date/source_time`. Verificar otras distribuidoras y evaluar las estadísticas de Recorder que, si existen, se importaron antes de esta corrección. |
| EXT-02 | En espera | Confirmar ventana histórica y comportamiento de consulta multimensual con una petición permitida; anotar el límite observado, sin repetir llamadas durante un rate limit. |
| EXT-03 | Pendiente | Confirmar términos de uso, MFA/reauth, cadencia de publicación y límites de consulta directamente con fuentes autorizadas. |
| EXT-04 | En curso | La simulación controlada de julio con export corregido v3 completó carga y cálculo CNMC, sin reconsultar Datadis. El código recalcula meses naturales cerrados con curva medida completa y un contrato fechado único que cubra el mes, guarda estimaciones mensuales y publica una estadística Recorder distinta de `_tariff_cost`. La integración ya no permite autoconsumo configurable ni envía datos de autoconsumo o excedentes: los parámetros solares observados permanecen desactivados/cero hasta confirmar la semántica de la ruta CNMC y la calidad de las lecturas. La semántica de etiquetas se contrastó con una muestra web/API de agosto y el mapeo parser→CSV tiene regresión offline. `--inspect-sanitized` audita esquema, mapeo y cobertura de exports v3 sin red e informa la aptitud CNMC sin transmitir. Siguen sin validarse otros períodos, autoconsumo, exportación, días DST, límites/retención y paridad con una factura conocida. |
| EXT-05 | Pendiente | Reunir fixtures reales saneados de respuestas representativas por distribuidora y completar la matriz de campos/unidades; no incorporar CUPS, credenciales ni datos de cuenta. |

### 5. Distribución y mantenimiento

| ID | Estado | Trabajo y criterio de salida |
|---|---|---|
| REL-01 | Hecho | Canal inicial decidido: HACS, con el código alojado en [lumeou/energy_data](https://github.com/lumeou/energy_data) ([ADR-REL-01](../decisions/ADR-REL-01-hacs-distribution.md)). |
| REL-02 | Pendiente | Definir versionado, migraciones de Config Entry/Store/entidades, política de soporte y proceso de release. |
| REL-03 | Hecho | Registrar la base de compatibilidad en [VERSIONS.md](../../VERSIONS.md); solo HA 2026.11.3 está fijado en el entorno de desarrollo y 2026.12 aún no está certificado. |
| REL-04 | Pendiente | Usar la Quality Scale de Home Assistant como checklist progresiva; no anunciar nivel/certificación sin completar sus requisitos aplicables. |
| REL-05 | Pendiente | Crear o confirmar [lumeou/energy_data](https://github.com/lumeou/energy_data), revisar el código antes de subirlo y, al cerrar los gates del MVP, preparar la publicación HACS: completar metadatos/enlaces, añadir branding y comprobar los requisitos vigentes de HACS. La visibilidad queda por decidir; debe ser accesible públicamente para una distribución general. |

### 6. Documentación del producto y consolidación

| ID | Estado | Trabajo y criterio de salida |
|---|---|---|
| DOC-01 | Hecho | Separar guías finales de usuario, arquitectura y desarrollo de la hoja de ruta de ejecución y del registro de pruebas externas. |
| DOC-02 | Hecho | Añadir [ADR index y plantilla](../decisions/README.md), y registrar decisiones materiales de producto, arquitectura, datos y calidad. |
| DOC-03 | Hecho | Añadir la skill de consolidación y hacer obligatoria su revisión al cerrar cada iteración de implementación. |
| DOC-04 | Hecho | Retirar el plan inicial tras migrar requisitos, decisiones, referencias, validaciones y tareas a documentación activa y comprobar enlaces/referencias. |
| DOC-05 | Pendiente | En cada iteración de implementación, actualizar guías/roadmap/ADR/VERSIONS solo donde cambie la verdad del producto y verificar enlaces y afirmaciones. |

## Bloqueos y dependencias

1. **Rate limit Datadis:** el 2026-12-05 la petición de consumo recibió HTTP
   429 después de obtener suministros y contratos. El usuario informó después
   que una descarga de consumo de agosto de 2025 terminó correctamente. Esto
   confirma que esa consulta respondió, pero no determina la causa ni el
   cooldown del 429 anterior. Si vuelve a ocurrir un 429, detener los intentos;
   las pruebas live futuras siguen requiriendo decisión explícita del usuario.
2. **Precisión y límites CNMC:** el export corregido de julio fue aceptado y
   produjo una estimación. Esto verifica el flujo para esa curva, no la paridad
   con una factura ni el comportamiento ante días DST, otros períodos o límites
   de retención/consulta. Las horas irresueltas por DST pueden impedir usar
   ciertas curvas; cualquier nuevo envío live requiere autorización explícita.
3. **Calidad de factura:** no se puede prometer paridad exacta hasta acordar
   redondeos y comprobar las bases fiscales frente a importes conocidos.
4. **Distribución:** HACS es el canal inicial decidido, pero no publicar ni
   declarar soporte general antes de resolver los gates anteriores y definir
   el proceso de mantenimiento y release. La posible contribución a Home
   Assistant Core se revisará cuando el proyecto esté más maduro.

## Reglas para la fase externa

No ejecutar validaciones live de Datadis ni CNMC en CI, automáticamente o como
respuesta implícita a «continúa». Para Datadis, esperar a que el usuario
confirme que el rate limit ya no aplica y autorice el siguiente intento. Una
validación CNMC requiere además un resultado Datadis suficiente y autorización
explícita de transferencia. Registrar el resultado saneado en
[validation-log.md](validation-log.md).

## Fuera del MVP

- Monitorización eléctrica en tiempo real.
- Importación de facturas reales.
- Migración de CSV/estadísticas personales desde `ufd_energy`.
- Dependencia obligatoria de `energy_periods` o cliente propio ESIOS.
- Tarjeta Lovelace propia.
- Definir o mantener calendarios de precios/vigencias dentro de Energy Data;
  corresponden a las entidades fuente seleccionadas por el usuario.
- Recuperación ilimitada fuera del histórico almacenado o del máximo backfill
  que permita cada proveedor.
- Afirmar compatibilidad de Datadis o CNMC que no esté verificada.
