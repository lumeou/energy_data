# Hoja de ruta del proyecto

**Fuente de verdad del trabajo pendiente:** este documento.

**Última revisión:** 2026-12-05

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

## Cola de ejecución: trabajo antes de Datadis

Esta es la secuencia operativa que se usa cuando el usuario dice «continúa» o
«siguiente tarea». Avanzar por el primer elemento **Listo** o **En curso**; no
elegir tareas al azar de las tablas temáticas posteriores. Un elemento
«Esperando al usuario» o «Bloqueado externo» no autoriza a hacer suposiciones
ni a iniciar una llamada externa.

| Orden | ID | Estado | Tarea, salida y dependencia |
|---:|---|---|---|
| 1 | OFF-01 | Hecho | Añadidas pruebas HA de `button.press` para sincronizar, reprocesar y simular CNMC; las acciones de coordinador se mockean. Sin opt-in, el botón queda no disponible y el coordinador rechaza la simulación antes de llamar al cliente CNMC. |
| 2 | OFF-02 | Hecho | Verificación local inicial: `uv run pytest -q` (72 passed), `uv run ruff check .` y `uv run mypy custom_components/energy_data` correctos. Pytest muestra cinco warnings de deprecación de dependencias. La medición de cobertura inicial fue 83% global; QS-03 elevó después todos los módulos ejecutables por encima del 95%. |
| 3 | OFF-03 | Hecho | Revisadas las reglas oficiales de Quality Scale frente a HA 2026.11.3. Las brechas y condiciones de aplicabilidad se registran abajo; no se declara tier ni certificación. |
| 4 | QS-01 | Hecho | Matriz offline de Config Flow completa (100% de cobertura); cubre errores, recuperación, duplicados y validaciones. Las guías ES/EN explican cómo retirar cada entrada; `async_remove_entry` elimina solo la caché local de esa entrada. Verificado: 43 pruebas focalizadas pasan. |
| 5 | QS-02 | Hecho | `sensor.py` declara `PARALLEL_UPDATES = 0` y `button.py` declara `1` para serializar acciones. Las tres acciones de botón propagan fallos por `button.press`; la sincronización comprueba el estado final del coordinador, que normalmente consume `UpdateFailed`. Pruebas confirman un solo log al perder conexión y otro al recuperarla. Todo validado sin tráfico live. |
| 6 | QS-03 | Hecho | Cobertura por módulo superior al 95% y suite offline verificada: 236 pruebas pasan, 98.63% global; el coordinador alcanza 100%. El contrato `api/provider.py` se excluye del informe de ejecución por ser un `Protocol` sin lógica; mypy valida la conformidad del cliente. |
| 7 | QS-CORE | Aplazado | La distribución inicial será mediante HACS desde el repositorio GitHub indicado (REL-01, ADR-0012). Reconsiderar una contribución a Home Assistant Core cuando el proyecto esté más maduro; no preparar ahora sus metadatos ni declarar un tier. |
| 8 | DEC-01 | Hecho | Mantener precisión interna: la diferencia de un céntimo se acepta. El modelo no representa las líneas de factura ni sus agrupaciones por período, por lo que redondear el total no garantiza paridad (ADR-0011). No usar la factura real como fixture. |
| 9 | DEC-02 | Hecho | No se almacenan vigencias de base EUR/kWh o EUR/día ni de imponibilidad; la configuración actual se aplica a todo el histórico al reprocesar. El valor o ausencia del sensor externo determina cuándo aplica el cargo (ADR-0010). |
| 10 | GATE-DATADIS | Bloqueado externo | Una validación controlada de Datadis solo cuando haya pasado el rate limit y el usuario indique que se puede reintentar. No se conoce un cooldown oficial ni hacer reintentos automáticos. |
| 11 | GATE-CNMC | Bloqueado externo | Validar CNMC después de una curva Datadis completa, medida y no ambigua, y con autorización explícita vigente. |

OFF-01 a OFF-03, QS-01 a QS-03 y DEC-01/DEC-02 están cerradas. No queda otra
tarea **Listo** o **En curso** en esta cola: QS-CORE se aplaza hasta que el
proyecto esté más maduro y las validaciones de Datadis/CNMC siguen bloqueadas
por sus gates. No hacer llamadas live mientras siga vigente el bloqueo
indicado en GATE-DATADIS.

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

## Objetivo del MVP

Una integración personalizada de Home Assistant que:

1. Cree una Config Entry independiente por suministro/CUPS y no mezcle sus
   datos.
2. Sincronice datos eléctricos disponibles a través de un adaptador Datadis
   experimental, con errores, calidad y límites explícitos.
3. Exponga entidades y estadísticas solo para datos cuya semántica y calidad
   estén representadas; no convierta huecos, estimaciones o tiempos ambiguos
   en lecturas válidas.
4. Calcule una estimación de la tarifa configurada a partir de entidades
   genéricas seleccionadas por el usuario y del histórico de Recorder.
5. Permita una simulación PVPC externa mediante CNMC solo con opt-in por
   entrada y acción explícita.
6. Importe/procese los datos localmente, permita reprocesar costes y muestre la
   cobertura, sin importar facturas reales ni sustituir un contador en tiempo
   real.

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
- [ ] Los cálculos de coste, redondeo y bases fiscales están contrastados con
  ejemplos conocidos y se describen como estimaciones, no como una factura
  reconstruida.
- [ ] La simulación CNMC funciona con una prueba controlada autorizada, su
  contrato y límites están suficientemente documentados, y ninguna llamada
  ocurre sin opt-in y acción del usuario.
- [ ] Ruff, mypy y pruebas automatizadas pasan; CI no realiza tráfico real.
- [ ] Guías de usuario en español e inglés, arquitectura, guía de desarrollo,
  ADRs y compatibilidad reflejan el comportamiento real.

## Hoja de ruta y tareas

### 0. Evidencia y límites de servicios externos

| ID | Estado | Trabajo y criterio de salida |
|---|---|---|
| EXT-01 | En curso | Validar con Datadis autenticación, selección de suministro, endpoints y datos de contratos/consumo/potencia; registrar solo resultados saneados y no presentar la API privada como contrato oficial. |
| EXT-02 | En espera | Confirmar ventana histórica y comportamiento de consulta multimensual con una petición permitida; anotar el límite observado, sin repetir llamadas durante un rate limit. |
| EXT-03 | Pendiente | Confirmar términos de uso, MFA/reauth, cadencia de publicación y límites de consulta directamente con fuentes autorizadas. |
| EXT-04 | En espera | Tras resolver el bloqueo de Datadis, repetir una validación controlada de CNMC solo si sigue autorizada; comprobar carga, respuesta, semántica, DST, límites y retención. La ejecución del 2026-12-05 quedó detenida antes de CNMC. |
| EXT-05 | Pendiente | Reunir fixtures reales saneados de respuestas representativas por distribuidora y completar la matriz de campos/unidades; no incorporar CUPS, credenciales ni datos de cuenta. |

### 1. Base del proyecto y arquitectura

| ID | Estado | Trabajo y criterio de salida |
|---|---|---|
| ARC-01 | Hecho | Fronteras de proveedor, modelos normalizados, cálculo independiente de HA, Config Entry por suministro y uso de APIs nativas documentados en arquitectura y ADRs. |
| ARC-02 | Hecho | Registrar las decisiones materiales retrospectivas y mantener una plantilla/índice ADR; los detalles no confirmados quedan como preguntas abiertas, no como decisiones implícitas. |
| ARC-03 | Pendiente | Volver a revisar API Recorder y requisitos de Home Assistant al cambiar la versión mínima; validar explícitamente cualquier API interna usada. |
| ARC-04 | Aplazado | Añadir proveedores adicionales solo después de validar el límite actual y definir evidencia/contrato por proveedor. |

### 2. Adaptador y datos Datadis

| ID | Estado | Trabajo y criterio de salida |
|---|---|---|
| DAT-01 | En curso | Terminar verificación real de cliente y normalización con una muestra controlada por distribuidora; actualmente solo una parte del flujo ha sido probada en vivo. |
| DAT-02 | Hecho | Persistir contratos, consumo y demanda máxima de forma independiente, con cursor por recurso, solapamiento de corrección de tres días e idempotencia; cobertura offline de fallos 429. |
| DAT-03 | Pendiente | Verificar el backfill completo y multimensual después de conocer la ventana y los límites reales. El solapamiento de tres días no evita volver a solicitar un mes completo cuando la API tiene granularidad mensual. |
| DAT-04 | En curso | Completar el inventario de señales útiles (consumo, excedentes, generación, autoconsumo, demanda máxima y contrato) y habilitar solo aquellas que estén disponibles y normalizadas. |
| DAT-05 | Pendiente | Revisar el manejo de MFA y los escenarios de expiración/reauth con evidencia real; asegurar que los errores se muestran sin exponer secretos. |

### 3. Modelo de tarifa y estimaciones

| ID | Estado | Trabajo y criterio de salida |
|---|---|---|
| TAR-01 | Hecho | Configurar precio horario, coste diario agregado de potencia, cargos diarios, impuestos, excedentes y cargos adicionales seleccionables como sensores genéricos; no depender de `energy_periods`. |
| TAR-02 | Hecho | Leer histórico horario de Recorder, validar unidades/estado/clase, modelar días locales de 23/25 horas y propagar huecos como cobertura incompleta. |
| TAR-03 | Hecho | Reprocesar estadísticas a partir de lecturas locales y cambios de precios sin llamar al proveedor; verificado con Recorder temporal y datos sintéticos. |
| TAR-04 | Hecho | La comparación con el ejemplo de factura compartido identificó una diferencia de un céntimo por redondeo de líneas. DEC-01 acepta conservar precisión interna y no imitar líneas que el modelo no representa (ADR-0011); no se conservan importes ni lecturas del ejemplo. |
| TAR-05 | Pendiente | Verificar sensores concretos de precio de excedentes y de tarifa seleccionados por usuarios; no inferir compatibilidad por nombre o integración de origen. |
| TAR-06 | Aplazado | Varias ofertas de mercado libre simultáneas, comparación de comercializadoras y proyección estacional/anual. |
| TAR-07 | Hecho | No se versionan cambios de base/imponibilidad: la configuración actual se aplica al reprocesar todo el histórico. El valor o ausencia del sensor elegido determina la vigencia del cargo; ausencia/cero significa no aplica y no vuelve parcial el día (ADR-0010). |

### 4. Entidades, estadísticas y experiencia de uso

| ID | Estado | Trabajo y criterio de salida |
|---|---|---|
| UX-01 | En curso | Revisar catálogo y traducciones de sensores/botones contra el contrato real de Datadis y el estado de cada cálculo. |
| UX-02 | Hecho | Identificadores derivados de forma opaca y estable; no hay IDs publicados todavía. Antes de una publicación, congelar las identidades y preparar migración para cualquier cambio posterior. |
| UX-03 | Hecho | Advertir que estadísticas de Datadis y una fuente local como Envoy pueden duplicar importación en el panel Energy; participación en el panel sigue siendo opcional. |
| UX-04 | Hecho | Cobertura offline de Config Flow, opciones y ciclo de vida; incluye errores de credenciales/conexión, recuperación, actualización de contraseña y retirada aislada por entrada. `config_flow.py` tiene 100% de cobertura. La compatibilidad con el mínimo declarado sigue pendiente de verificación explícita. |
| UX-05 | Aplazado | Tarjeta Lovelace propia; usar sensores y tarjetas estándar para el MVP. |
| UX-06 | Pendiente | Decidir si hace falta una plataforma de diagnósticos; si se implementa, validar explícitamente que redacta CUPS, credenciales, tokens y respuestas. |

### 5. Distribución y mantenimiento

| ID | Estado | Trabajo y criterio de salida |
|---|---|---|
| REL-01 | Hecho | Canal inicial decidido: HACS, con el código alojado en [lumeou/energy_data](https://github.com/lumeou/energy_data) (ADR-0012). |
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

1. **Rate limit Datadis:** la validación del 2026-12-05 obtuvo suministros y
   contratos, pero la petición de consumo recibió HTTP 429. No se llamó a CNMC.
   No se deben repetir llamadas hasta que el usuario decida reintentar una vez
   que haya pasado el cooldown aplicable.
2. **Datos completos para CNMC:** la prueba externa depende de una curva de
   consumo medida, completa y temporalmente no ambigua; las horas no resueltas
   pueden impedirla.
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
- Comparación de ofertas comerciales, múltiples tarifas simultáneas y tarjeta
  Lovelace propia.
- Afirmar compatibilidad de Datadis o CNMC que no esté verificada.
