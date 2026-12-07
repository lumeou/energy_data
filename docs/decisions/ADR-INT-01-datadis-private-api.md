# ADR-INT-01: Adaptador para la API privada de Datadis

- **Estado:** aceptada para implementación experimental; validación real parcial
- **Fecha:** 2026-12-07

## Contexto

El alcance inicial seleccionó Datadis como primera fuente, pero la documentación pública consultada no describe un contrato de API para integraciones. La versión 2026.10.5 de `homeassistant-edata` declara la dependencia `e-data==2.2.4`; el README de `python-edata` identifica explícitamente su conector como cliente de la API privada de Datadis. El código público observado expone estas rutas:

- `POST https://datadis.es/nikola-auth/tokens/login`
- `GET https://datadis.es/api-private/api/get-supplies-v2`
- `GET https://datadis.es/api-private/api/get-contract-detail-v2`
- `GET https://datadis.es/api-private/api/get-consumption-data-v2`
- `GET https://datadis.es/api-private/api/get-max-power-v2`

La referencia indica un token Bearer, ventanas de consulta por mes (`YYYY/MM`), consumo horario y máximo histórico aproximado de dos años. Entre los campos observados están `consumptionKWh`, `obtainMethod`, `surplusEnergyKWh`, `generationEnergyKWh`, `selfConsumptionEnergyKWh`, `maxPower` y `contractedPowerkW`. Son observaciones de una implementación de terceros, no garantías de Datadis; la respuesta puede variar por distribuidora.

El usuario aprobó avanzar con este mecanismo privado y aceptar el riesgo de rotura, siempre que las llamadas reales se inicien desde el entorno local. Las credenciales se introdujeron localmente en la herramienta de validación y no se compartieron en la conversación.

## Decisión

Implementar el cliente Datadis detrás de la frontera `api/provider.py`, con autenticación, serialización, validación y normalización propias. No añadir `e-data` como dependencia ni copiar su implementación. Tratar endpoints, campos y límites como detalles experimentales y configurables en un único adaptador.

Solo los datos con estructura y calidad validadas se normalizarán. Campos opcionales ausentes o inválidos permanecerán ausentes; nunca se convertirán silenciosamente en cero. Las respuestas, CUPS, credenciales y tokens no se escribirán en logs, diagnósticos ni fixtures. Las pruebas usarán respuestas sintéticas/saneadas y mocks, sin tráfico a Datadis.

## Consecuencias y límites

- El adaptador puede dejar de funcionar si Datadis cambia o bloquea su API privada; no se puede prometer compatibilidad oficial.
- Una comparación autorizada de la descarga web del 2025-08-01 con la exportación normalizada de la API confirmó para esa muestra que `timeCurve.date/time` marca el fin: 13 valores no vacíos coincidieron en la misma fecha/hora y la fila web `24:00` coincidió con la fila API `00:00` de la misma fecha. El adaptador convierte esos finales a inicios internos y conserva las etiquetas de origen. Esto no es un contrato oficial ni confirma el comportamiento de otras distribuidoras; véase [ADR-DATA-02](ADR-DATA-02-time-and-data-quality.md) y el [registro de validación](../project/validation-log.md).
- Una referencia comunitaria documenta un `429` para repetir una consulta en 24 horas, pero no es documentación oficial ni confirma que la regla se aplique a todos los endpoints. La consulta de consumo observada usa meses; cambiar el día dentro del mismo mes no cambia sus parámetros. Una ejecución anterior de la utilidad no identificaba el endpoint que falló; ahora informa cada llamada y permite aislar consumo en otro mes. En la ejecución del 2026-12-05, la salida identificó un `429` en consumo después de obtener contratos; la prueba se detuvo antes de CNMC.
- MFA, condiciones de uso, frecuencia de publicación, límite histórico y ventana exacta de rate limits siguen sin confirmación directa. Datadis no envió `Retry-After` en los `429` observados; el cliente ya no interpreta esa cabecera.
- Las capacidades no verificadas no se presentarán como sensores disponibles ni como lecturas de cero.
- No se harán llamadas desde CI ni automáticamente. Las validaciones en vivo deben seguir iniciándose y controlándose localmente por el usuario.
- Las lecturas de la herramienta siguen siendo efímeras por defecto. Un flag opt-in puede exportar a un archivo local nuevo solo lecturas normalizadas del periodo seleccionado; no incluye CUPS, credenciales, respuesta cruda ni campos desconocidos. El archivo conserva datos de consumo privados y no se debe compartir ni versionar.

## Evidencia consultada

- [homeassistant-edata, manifest de la versión consultada](https://github.com/uvejota/homeassistant-edata/blob/dev/custom_components/edata/manifest.json)
- [python-edata, README](https://github.com/uvejota/python-edata/blob/dev/README.md)
- [python-edata, conector Datadis consultado](https://github.com/uvejota/python-edata/blob/dev/edata/providers/datadis.py)
- [homeassistant-edata, issue 138: rate limit reportado para get-max-power](https://github.com/uvejota/homeassistant-edata/issues/138)
- [Home Assistant: Config Flow](https://developers.home-assistant.io/docs/config_entries_config_flow_handler/)
- [Home Assistant: DataUpdateCoordinator](https://developers.home-assistant.io/docs/integration_fetching_data/)
- [Home Assistant: Sensor y estadísticas de largo plazo](https://developers.home-assistant.io/docs/core/entity/sensor/)
