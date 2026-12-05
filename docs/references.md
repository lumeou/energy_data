# Referencias técnicas

Estas fuentes preservan el contexto de investigación del proyecto. Los
proyectos comunitarios se usan como referencias de comportamiento/capacidades,
no como especificaciones oficiales ni implementaciones para copiar. Verifica
la documentación oficial vigente antes de cambiar APIs de Home Assistant,
requisitos de publicación o compatibilidad.

## Proyectos de referencia

- [`ufd_energy`](https://github.com/lumeou/ufd_energy): referencia de sensores
  tarifarios, reproceso, proyección y autoconsumo.
- [`pvpc_energy`](https://github.com/yinyang17/pvpc_energy): upstream de
  referencia histórica para PVPC.
- [`homeassistant-edata`](https://github.com/uvejota/homeassistant-edata) y
  [`python-edata`](https://github.com/uvejota/python-edata): referencias de
  integración Datadis. El cliente observado se basa en endpoints privados y
  no certifica el contrato del proveedor.
- [`Enchufado`](https://github.com/Migux13/enchufado): referencia de
  adaptadores Datadis, costes y CNMC; no sustituye evidencia independiente.
- [`energy_periods`](https://github.com/lumeou/energy_periods): referencia de
  periodos, tarifas vigentes y sensores; Energy Data no tiene dependencia
  obligatoria de este proyecto.
- [`espinaydelfin`](https://github.com/lumeou/espinaydelfin): referencia de
  herramientas de desarrollo Python y Home Assistant; las versiones no se
  trasladan automáticamente.

## Documentación oficial de Home Assistant

- [Config Flow](https://developers.home-assistant.io/docs/config_entries_config_flow_handler/)
- [Fetching data y DataUpdateCoordinator](https://developers.home-assistant.io/docs/integration_fetching_data/)
- [Sensor entities y estadísticas](https://developers.home-assistant.io/docs/core/entity/sensor/)
- [Integration Quality Scale](https://developers.home-assistant.io/docs/core/integration-quality-scale/)
- [Pruebas de Home Assistant](https://contributors.home-assistant.io/core/development/testing/)
- [Spain electricity hourly pricing (PVPC)](https://www.home-assistant.io/integrations/pvpc_hourly_pricing/)
- [Publicar una integración en HACS](https://hacs.xyz/docs/publish/integration/)
- [Home Assistant Marketplace](https://contributors.home-assistant.io/marketplace/)

Antes de usar una firma API, comprobarla en la documentación para la versión
mínima declarada y actualizar [VERSIONS.md](../VERSIONS.md) y pruebas si
procede. La llamada de estadísticas horarias de Recorder actualmente usada es
interna; su revisión está registrada en el
[roadmap](project/roadmap.md).
