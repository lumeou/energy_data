# ADR-ARCH-01: Fachada de captura con frontera de proveedor

- **Estado:** aceptada
- **Registrado:** 2026-12-05
- **Tipo:** arquitectura

## Contexto

Energy Data debe permitir adaptar nuevos proveedores sin propagar sus detalles
por la integración. El código ya declara `EnergyDataProvider`, pero todavía
construye `DatadisClient` en `__init__.py` y `config_flow.py`; el coordinador
importa errores y el límite histórico de Datadis. Algunos modelos del núcleo
también deben revisarse para distinguir campos canónicos de semántica
específica del proveedor.

## Decisión

- Mantener una fachada de captura pequeña sobre los adaptadores. La fachada
  ofrece operaciones de autenticación/selección y recuperación de datos en
  modelos normalizados, con una taxonomía de errores neutral.
- Aislar en cada adaptador la autenticación y su configuración, traducción de
  errores, límites históricos, granularidad/paginación de consultas y
  restricciones de rate limit.
- El coordinador y la lógica de dominio dependen solo de la fachada, modelos
  normalizados y errores neutrales. No importan clientes, excepciones ni
  helpers de fechas específicos del proveedor.
- La calidad de lecturas se normaliza en el adaptador a `measured`,
  `estimated` o `unknown`; los modelos compartidos no interpretan etiquetas
  propietarias. `Supply` puede transportar el contexto mínimo de enrutamiento
  que exija el adaptador actual, pero el coordinador no debe interpretarlo.
- El setup de la integración y Config Flow construyen y utilizan esa misma
  frontera. La experiencia de credenciales puede seguir siendo específica del
  proveedor sin trasladar sus detalles al coordinador.
- No crear un framework genérico de plugins ni implementar un segundo
  proveedor hasta que se elija y valide uno.
- Conservar los valores normalizados en los modelos compartidos. El contexto
  necesario para enrutar el adaptador actual puede atravesar `Supply`, sin
  interpretación fuera de la frontera; revisar su forma antes de añadir otro
  proveedor.

## Alternativas consideradas

- Considerar suficiente el `Protocol` y la inyección actuales: descartada,
  porque la construcción, los errores y los límites de Datadis todavía
  aparecen fuera del adaptador.
- Crear desde ahora un registry extensible y un sistema de plugins: descartada
  por no existir más de un proveedor implementado.
- Implementar de inmediato otro proveedor para probar la arquitectura:
  aplazada; una prueba con un proveedor falso debe verificar primero que el
  coordinador no depende de Datadis.

## Consecuencias y límites

- La fachada implementada por [ARC-06](../project/roadmap.md) precede a ampliar
  la configuración económica a múltiples perfiles (TAR-06).
- `Supply` conserva `distributor_code` y `point_type` porque Datadis los usa al
  consultar contratos, consumo y demanda; setup los compone y el coordinador
  los pasa sin inspeccionarlos. Si se selecciona una fuente que no comparte
  esos conceptos, se revisará el modelo antes de implementar ese adaptador.
- `tariff_period` queda como anotación opcional de origen, sin interpretación
  en los cálculos; el adaptador puede dejarla vacía si no dispone de ese dato.
- Los Stores que aún contienen `obtain_method` se convierten al formato de
  calidad normalizada al cargarse, sin perder el histórico local.
- Datadis continúa siendo el único adaptador real y su compatibilidad sigue
  siendo experimental. Esta decisión no promete soporte para un proveedor
  todavía no implementado.
- La frontera debe seguir siendo pequeña: solo abstraer diferencias reales de
  captura y normalización, sin anticipar capacidades desconocidas de futuros
  proveedores.

## Evidencia

- Aclaración del usuario: «sí, no hace falta un sistema genérico de plugins,
  pero sí una frontera bien definida, como la fachada que propones».
- Revisión de `coordinator.py`, `__init__.py`, `config_flow.py`,
  `api/provider.py` y `models.py`.
