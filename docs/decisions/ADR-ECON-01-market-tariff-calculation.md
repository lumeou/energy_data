# ADR-ECON-01: Cálculo de la tarifa de mercado configurada

- **Estado:** aceptada
- **Fecha:** 2026-12-05

## Contexto

El MVP debe estimar una tarifa de mercado libre usando entidades seleccionadas
por el usuario y el histórico de Home Assistant Recorder. El proyecto local
`ufd_energy` sirve como referencia de paridad funcional, pero Energy Data debe
mantener entradas genéricas, tipadas y sin depender de esa integración ni de
`energy_periods`.

La implementación de referencia contempla precio horario de energía, coste
diario de potencia, alquiler del contador, financiación del bono social,
impuesto eléctrico, IVA y compensación de excedentes. El cálculo de mercado
libre debe consumir sensores horarios efectivos y no conocer la estructura de
periodos de cada tarifa.

## Decisión

- El precio de energía es el único componente requerido. Los demás son
  opcionales y se seleccionan como entidades `sensor` genéricas.
- La potencia se configura únicamente como un coste diario total en EUR/día,
  ya combinado entre todos los periodos. Energy Data no configura ni calcula
  precios de potencia por periodo.
- Alquiler del contador y financiación del bono social se expresan en EUR/día;
  las tasas de impuesto eléctrico e IVA en porcentaje; los precios de energía
  y compensación de excedentes en EUR/kWh.
- Se pueden configurar cargos adicionales en cantidad variable. Cada cargo
  selecciona un sensor histórico y una base de EUR/kWh o EUR/día, además de
  indicar si forma parte de la base del impuesto eléctrico. Esta opción no
  modifica la base del IVA: todos los cargos adicionales configurados se
  incluyen en ella. Un concepto no debe seleccionarse a la vez como entrada
  fija y cargo adicional; para dar tratamiento fiscal configurable a la
  financiación del bono social, se puede usar un cargo EUR/día y dejar vacía
  la entrada fija de bono social.
- Los sensores requeridos deben estar disponibles, tener valor numérico finito,
  clase `measurement` e histórico horario. No se usa el estado actual como
  sustituto del histórico. La ausencia de una lectura requerida hace parcial
  el día; un componente que no se configura se excluye del total. Para cargos
  adicionales, la ausencia o el cero indican que el cargo no aplica a ese
  intervalo, según
  [ADR-ECON-02](ADR-ECON-02-additional-charge-applicability.md).
- Los cargos diarios se reparten entre las horas reales del día local, también
  en días de 23 o 25 horas. El excedente se resta del coste de energía.
- Para mantener paridad con el cálculo local de referencia, el impuesto
  eléctrico se aplica a energía, potencia, financiación del bono social y
  crédito de excedentes. El IVA se aplica a esos componentes, al alquiler del
  contador y al impuesto eléctrico. Esto describe el modelo de cálculo, no una
  afirmación de que sus bases representen todas las facturas o regímenes
  fiscales.
- Los importes mensuales y su proyección usan únicamente días completos para
  las entradas requeridas. La proyección del mes natural es el coste de los
  días completos dividido por esos días y multiplicado por el número de días
  del mes; no es una extrapolación estacional/anual. “Completo” significa
  completo para las entradas requeridas, no que se incluyan cargos que el
  usuario dejó sin configurar.

## Consecuencias y límites

- Las entidades de potencia contratada de Datadis pueden seguir usándose para
  otros sensores y para la simulación PVPC de CNMC, pero no para calcular la
  tarifa de mercado libre.
- Las opciones antiguas de precio de potencia P1/P2 no se aplican. El usuario
  debe configurar un sensor con el coste diario total; hasta entonces, la
  cobertura de tarifa se mantiene parcial.
- Las entidades de mercado libre requieren estadísticas horarias de Recorder.
  Los helpers sin estadísticas necesitan un sensor compatible con `measurement`
  que conserve histórico.
- Los sensores resumen muestran totales y componentes agregados de días
  completos; los importes siguen siendo estimaciones y no reconstrucciones de
  factura. La política de redondeo se detalla en
  [ADR-ECON-03](ADR-ECON-03-invoice-rounding.md).
- Cada cargo adicional tiene un sensor mensual con identidad basada en su ID
  estable de configuración. Al eliminar el cargo se retira su entidad del
  registro; editarlo conserva esa identidad.
- Las pruebas usan datos sintéticos. No se han validado tarifas reales ni se
  han hecho llamadas externas para este cálculo.
