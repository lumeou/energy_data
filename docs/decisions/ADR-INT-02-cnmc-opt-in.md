# ADR-INT-02: Simulación PVPC externa mediante CNMC

- **Estado:** aceptada; validación externa del contrato pendiente
- **Fecha:** 2026-12-04
- **Revisión de alcance:** 2026-12-12

## Contexto

El alcance del MVP mantiene una estimación PVPC junto a la estimación de la tarifa configurada. La simulación requiere enviar curvas horarias de consumo a un servicio externo y asociarlas al suministro. Esos datos son sensibles y el servicio web no ofrece, en la evidencia revisada hasta ahora, un contrato de API estable que permita confirmar de forma independiente el formato, la semántica de los resultados o la retención.

El usuario aceptó la implementación siguiendo el comportamiento de referencia de `ufd_energy` y autorizó pruebas controladas. Una ejecución de julio completó carga y cálculo CNMC, pero no verifica otros meses, autoconsumo, paridad con factura, límites o retención. Una ejecución distinta se detuvo por un `429` de Datadis antes de llegar al paso CNMC. No se necesitan credenciales CNMC.

## Decisión

- La opción está desactivada por defecto e independiente para cada entrada/CUPS.
- Habilitarla requiere un código postal de cinco cifras. La transferencia solo ocurre después de que el usuario pulse el botón de simulación de esa entrada.
- La simulación CNMC actual solo usa la curva horaria de consumo medido, el código postal y los datos contractuales disponibles. La integración no ofrece una opción de autoconsumo ni envía lecturas de exportación.
- La petición observada conserva `autoconsumo=false`, `energiaAutoconsumo=0` y `potenciaAutoconsumo=0`; no se asigna a esos campos una semántica distinta sin documentación o evidencia controlada para la ruta usada.
- La acción recalcula, mes a mes, los meses naturales cerrados con una curva horaria medida completa y un único contrato fechado que cubra todo el mes y aporte las dos potencias. No se envían lecturas estimadas, horas ambiguas ni datos ausentes convertidos a cero.
- Cada resultado mensual se conserva en el Store local y se importa a Recorder como una estadística CNMC PVPC independiente de las estadísticas `_tariff_cost`. Al volver a pulsar el botón se recalculan y reemplazan los meses guardados; un error CNMC deja intactos los resultados anteriores.
- La petición CNMC incluye CUPS, código postal, potencias contratadas y curva horaria. No se envían `selfConsumptionEnergyKWh` ni `surplusEnergyKWh`. Los datos personales de la petición, las respuestas crudas, CAU y credenciales no se registran.
- Los errores no se convierten en estimaciones de éxito, y no se registran el CUPS, la curva, las respuestas sin sanear ni otros datos de la petición.
- Las pruebas usan datos sintéticos y HTTP simulado. No se hacen llamadas a CNMC en pruebas ni automáticamente durante la sincronización.

## Consecuencias y límites

- Al activar la opción y pulsar el botón, el usuario autoriza la transferencia al simulador externo; esta integración no puede confirmar cómo CNMC procesa o retiene esos datos.
- El cliente se basa en un formato y rutas observados, no en un contrato estable verificado. El formato de carga, parámetros, respuesta, límites y tratamiento de transiciones DST siguen pendientes de verificación.
- Los datos `selfConsumptionEnergyKWh` de Datadis observados hasta ahora coincidían con la energía exportada. Se conservan como datos del proveedor, pero no se utilizan en CNMC hasta confirmar su semántica y la del endpoint.
- La integración no acredita que el simulador CNMC calcule compensación de excedentes ni que sus resultados reproduzcan una factura real; los campos solares de la ruta no tienen un contrato público verificado.
- Cualquier reintroducción del autoconsumo requiere confirmar la semántica de la ruta CNMC, establecer si la curva representa importación de red o demanda bruta, y disponer de lecturas horarias de autoconsumo fiables. La exportación requiere un parámetro de excedentes confirmado y sus condiciones económicas; no se debe enviar como autoconsumo.
- La estimación debe presentarse como resultado de simulación, no como factura ni importe garantizado.
- La acción puede realizar una petición por cada mes elegible del histórico; meses con contrato desconocido, sin cobertura contractual completa o con cambio de contrato dentro del mes se omiten. Un límite o error en cualquier petición interrumpe el recálculo sin borrar el conjunto anterior. No realizar llamadas automáticamente ni en CI. No solicitar ni usar credenciales CNMC; la interfaz actual no las requiere.

## Evidencia consultada

- [CNMC — Comparador de ofertas de energía](https://comparador.cnmc.gob.es/)
- Comportamiento de referencia de la integración local `ufd_energy`; los detalles del contrato de API no se consideran verificados por esa referencia.
