# ADR-PROD-02: Separación entre adquisición de datos y cálculo económico

- **Estado:** aceptada
- **Registrado:** 2026-12-05
- **Tipo:** producto, arquitectura, datos

## Contexto

Energy Data debe resolver dos necesidades relacionadas, pero distintas:
obtener datos eléctricos de proveedores y exponerlos en Home Assistant; y
calcular costes y estimaciones de factura a partir de esos datos y de las
condiciones tarifarias. El objetivo incluye gráficas y resultados por período para todo el histórico
disponible, comparando las tarifas que el usuario configure.

El código actual ya separa parcialmente los clientes en `api/` y las reglas
económicas en `costs/`. Sin embargo, Datadis es el único proveedor implementado,
las opciones permiten una sola configuración de tarifa y el coordinador
calcula resúmenes tarifarios del mes actual. No hay todavía una serie económica
histórica completa expuesta para graficar.

## Decisión

- El producto mantendrá dos responsabilidades explícitas:
  1. **Adquisición y exposición:** adaptadores de proveedor convierten sus
     respuestas en datos normalizados y con calidad explícita; la integración
     los persiste y los expone mediante entidades y estadísticas de Home
     Assistant.
  2. **Cálculo económico:** un dominio independiente del proveedor calcula
     costes a partir de consumo/excedentes y de entradas tarifarias
     seleccionadas en Home Assistant. No realiza peticiones de red ni depende
     de la forma de respuesta de un proveedor.
- Datadis es el primer proveedor, no el único que el diseño debe permitir. No
  se promete soporte para otros proveedores hasta implementar y validar cada
  adaptador por separado.
- La frontera entre proveedores y la integración sigue la fachada pequeña de
  [ADR-ARCH-01](ADR-ARCH-01-provider-facade.md).
- El cálculo deberá cubrir **todo el histórico almacenado localmente** y
  solicitar a cada proveedor el máximo backfill que este permita. No se
  promete recuperar datos que el proveedor no ofrezca ni una ventana ilimitada.
  Los intervalos sin datos o con entradas tarifarias incompletas deben seguir
  visibles como cobertura incompleta, nunca como ceros implícitos.
- Una tarifa de Energy Data es una **colección de entidades sensor** elegidas
  para sus conceptos (por ejemplo, precio horario de energía, coste diario de
  potencia, impuestos o compensación de excedentes). El usuario puede
  configurar varias colecciones y obtener cálculos históricos independientes
  y comparables para cada una, incluyendo PVPC y tarifas de mercado libre.
- PVPC es una modalidad regulada, no una oferta distinta de cada
  comercializadora de referencia. Lo habitual es un perfil PVPC por suministro
  y zona; la zona de Ceuta/Melilla tiene una serie horaria distinta de la
  peninsular/Balear/Canaria en la integración oficial de Home Assistant. Es
  razonable configurar varias ofertas de mercado libre. TAR-06 mantendrá los
  perfiles como colecciones genéricas de sensores, sin imponer tipo ni
  unicidad: un perfil PVPC adicional solo representa un escenario alternativo
  si sus sensores o supuestos difieren, no otra oferta regulada.
- Energy Data consume los valores históricos de esos sensores con la
  granularidad apropiada para cada concepto (por ejemplo, precio de energía
  por hora y cargos diarios por día). No define precios, calendarios ni
  vigencias tarifarias propios: la fuente seleccionada es responsable de
  ofrecer los valores horarios/diarios correspondientes, incluidos los cambios
  pasados o futuros que gestione.
- Los precios y componentes se seleccionan mediante entidades genéricas de
  Home Assistant. `energy_periods` puede gestionar las tarifas y ofrecer esas
  entidades, pero Energy Data no lo detecta ni lo requiere como dependencia.
- Los resultados siguen siendo estimaciones. “Todo el histórico” se refiere a
  cobertura de los datos y períodos disponibles, no a garantía de paridad con
  cada línea, redondeo o factura comercial.
- Se conservan por ahora los límites de paquete existentes (`api/`, `costs/`,
  modelos normalizados y coordinador). ARC-06 completó la frontera de captura
  descrita en ADR-ARCH-01 sin reestructuración masiva.

## Alternativas consideradas

- Limitar Energy Data a cálculos y delegar toda la adquisición a otra
  integración: descartada como objetivo de producto, porque Energy Data debe
  poder obtener y exponer datos mediante sus propios adaptadores.
- Mantener adquisición y cálculo dentro de un único modelo específico de
  Datadis: descartada porque impediría añadir fuentes sin contaminar las reglas
  económicas.
- Exigir `energy_periods` para modelar tarifas: descartada; se admiten
  entidades genéricas y otras integraciones compatibles.
- Hacer que Energy Data gestione un calendario o vigencias propios de cada
  tarifa: descartada; esos valores temporales pertenecen a la fuente de
  sensores elegida por el usuario.

## Consecuencias y límites

- El trabajo se desglosa en
  [ARC-06, TAR-06 e HIST-01](../project/roadmap.md); ARC-06 está completada y
  TAR-06 e HIST-01 están completadas.
- El alcance de backfill se limita a todo lo almacenado y al máximo intervalo
  que permita cada proveedor. Para Datadis, la implementación actual usa una
  ventana de dos años observada; la API es privada y esa ventana no constituye
  una garantía oficial.
- TAR-06 implementa perfiles nombrados con sensores y cargos independientes,
  manteniendo el perfil principal compatible con las opciones e identidades
  tarifarias anteriores. Cada perfil se calcula desde el histórico de Recorder
  y se expone mediante entidades de resumen mensual. HIST-01 añade consultas
  históricas horarias, diarias y mensuales por perfil, con cobertura explícita,
  una acción con respuesta y estadísticas horarias de Recorder para costes
  completos.
- Las guías de usuario documentan la acción histórica, la selección de perfil,
  las fechas locales inclusivas y cómo interpretar períodos sin cobertura
  completa.
- La configuración selecciona qué sensores forman cada perfil; el histórico
  de cada entidad determina sus valores temporales. La regla de que
  ausencia/cero en el sensor de un cargo adicional significa que no aplica en
  ese intervalo se mantiene
  ([ADR-ECON-02](ADR-ECON-02-additional-charge-applicability.md)).

## Evidencia

- Instrucción del usuario: «por un lado, la extracción de datos y puesta a
  disposición en forma de sensores, etc., admitiendo los proveedores que sean
  (ahora mismo datadis); por otro, el cálculo de costes / facturación,
  permitiendo configurar tarifas PVPC o mercado libre».
- Objetivo del usuario: «las gráficas y la generación / estimación de facturas
  para todo el histórico de datos, y su exposición».
- Criterio de histórico confirmado por el usuario: todo lo almacenado más el
  máximo backfill que permita cada proveedor, con cobertura explícita.
- Aclaración del usuario: «para energy_data una tarifa es simplemente una
  colección de sensores para cada uno de los conceptos»; Energy Data consume
  sus valores históricos y no administra sus vigencias.
- Documentación oficial de la [CNMC](https://www.cnmc.es/facil-para-ti/herramientas-utiles/energia):
  distingue la modalidad regulada PVPC de las ofertas de precio libre; su
  simulador PVPC corresponde a suministros de hasta 10 kW abastecidos por una
  comercializadora de referencia.
- Documentación de la integración oficial de [PVPC en Home Assistant](https://www.home-assistant.io/integrations/pvpc_hourly_pricing/):
  describe las series 2.0TD y Ceuta/Melilla, y permite configurar una instancia
  por zona geográfica.
- Inspección del código: `api/provider.py`, `api/datadis/`, `costs/`,
  `coordinator.py` y `costs/history.py`.
