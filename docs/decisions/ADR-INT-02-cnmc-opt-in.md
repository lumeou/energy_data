# ADR-INT-02: Simulación PVPC externa mediante CNMC

- **Estado:** aceptada; validación externa del contrato pendiente
- **Fecha:** 2026-12-04
- **Configuración manual de autoconsumo:** 2026-12-12

## Contexto

El alcance del MVP mantiene una estimación PVPC junto a la estimación de la tarifa configurada. La simulación requiere enviar curvas horarias de consumo a un servicio externo y asociarlas al suministro. Esos datos son sensibles y el servicio web no ofrece, en la evidencia revisada hasta ahora, un contrato de API estable que permita confirmar de forma independiente el formato, la semántica de los resultados o la retención.

El usuario aceptó la implementación siguiendo el comportamiento de referencia de `ufd_energy` y autorizó pruebas controladas. Una ejecución de julio completó carga y cálculo CNMC, pero no verifica otros meses, autoconsumo, paridad con factura, límites o retención. Una ejecución distinta se detuvo por un `429` de Datadis antes de llegar al paso CNMC. No se necesitan credenciales CNMC.

## Decisión

- La opción está desactivada por defecto e independiente para cada entrada/CUPS.
- Habilitarla requiere un código postal de cinco cifras. La transferencia solo ocurre después de que el usuario pulse el botón de simulación de esa entrada.
- La opción de autoconsumo está desactivada por defecto. Si se activa, el usuario introduce la potencia FV instalada y la fecha de instalación en formato `YYYY-MM-DD`.
- La acción recalcula, mes a mes, los meses naturales cerrados con una curva horaria medida completa y un único contrato fechado que cubra todo el mes y aporte las dos potencias. Desde la fecha FV configurada, el mes también debe tener completos los valores horarios de autoconsumo de Datadis. Si la fecha cae a mitad de mes, se omite ese mes y se aplica autoconsumo desde el siguiente mes completo. No se envían lecturas estimadas, horas ambiguas ni datos ausentes convertidos a cero.
- Cada resultado mensual se conserva en el Store local y se importa a Recorder como una estadística CNMC PVPC independiente de las estadísticas `_tariff_cost`. Al volver a pulsar el botón se recalculan y reemplazan los meses guardados; un error CNMC deja intactos los resultados anteriores.
- La petición CNMC incluye CUPS, código postal, potencias contratadas y curva horaria. Para los meses desde la fecha FV configurada, también incluye energía autoconsumida y potencia generable. No se registran esos valores ni respuestas crudas, CAU o credenciales.
- Los errores no se convierten en estimaciones de éxito, y no se registran el CUPS, la curva, las respuestas sin sanear ni otros datos de la petición.
- Las pruebas usan datos sintéticos y HTTP simulado. No se hacen llamadas a CNMC en pruebas ni automáticamente durante la sincronización.

## Consecuencias y límites

- Al activar la opción y pulsar el botón, el usuario autoriza la transferencia al simulador externo; esta integración no puede confirmar cómo CNMC procesa o retiene esos datos.
- El cliente se basa en un formato y rutas observados, no en un contrato estable verificado. El formato de carga, parámetros, respuesta, límites y tratamiento de transiciones DST siguen pendientes de verificación.
- Los datos `selfConsumptionEnergyKWh` de Datadis observados hasta ahora coincidían con la energía exportada. Se usan conforme a lo acordado, pero las estimaciones con autoconsumo pueden ser incorrectas hasta que Datadis corrija o aclare esos valores.
- Los datos horarios `selfConsumptionEnergyKWh` de Datadis observados hasta ahora coincidían con la energía exportada. Introducir manualmente potencia y fecha no resuelve esa incertidumbre; las estimaciones con autoconsumo pueden ser incorrectas.
- La estimación debe presentarse como resultado de simulación, no como factura ni importe garantizado.
- La acción puede realizar una petición por cada mes elegible del histórico; meses con contrato desconocido, sin cobertura contractual completa o con cambio de contrato dentro del mes se omiten. Un límite o error en cualquier petición interrumpe el recálculo sin borrar el conjunto anterior. No realizar llamadas automáticamente ni en CI. No solicitar ni usar credenciales CNMC; la interfaz actual no las requiere.

## Evidencia consultada

- [CNMC — Comparador de ofertas de energía](https://comparador.cnmc.gob.es/)
- Comportamiento de referencia de la integración local `ufd_energy`; los detalles del contrato de API no se consideran verificados por esa referencia.
