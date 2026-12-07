# Guía de desarrollo

Guía de trabajo local para el proyecto. Las fuentes oficiales y proyectos de
referencia están en [references.md](references.md). La arquitectura está en
[architecture.md](architecture.md), las decisiones en [decisions/](decisions/README.md)
y la prioridad de las tareas en [project/roadmap.md](project/roadmap.md).

## Entorno

La versión declarada requiere Python 3.14.2+ y fija Home Assistant 2026.11.3
para desarrollo. Consulta [VERSIONS.md](../VERSIONS.md) antes de actualizar la
versión mínima o usar una API de Home Assistant.

```powershell
uv sync --group dev
```

## Verificación local

Desde la raíz del proyecto:

```powershell
uv run pytest -q
uv run ruff check .
uv run mypy custom_components/energy_data
```

Para iterar en una unidad acotada, usa el selector de pytest correspondiente,
por ejemplo `uv run pytest tests/unit` o un archivo/caso concreto. Si un cambio
afecta a Config Flow, Recorder, entidades, reautenticación o almacenamiento,
ejecuta además las pruebas de integración HA que cubren ese comportamiento.

Los tests deben usar datos sintéticos/fixtures saneados y HTTP simulado. No
ejecutar validaciones live en CI. Antes de versionar fixtures o diagnósticos,
revisar que no contengan credenciales, tokens, CUPS, respuestas completas ni
lecturas identificables.

## Validación manual de Datadis

Las llamadas son opcionales y se ejecutan localmente, no desde pruebas. No
almacenar credenciales en variables, ficheros, argumentos de shell o historial
de terminal; el script pregunta por ellas mediante entrada oculta.

Para validar el flujo básico:

```powershell
uv run python -m scripts.validate_live_apis
```

El script pide el CUPS sin mostrarlo, presenta un resumen y no guarda datos por
defecto. La consulta de consumo de Datadis tiene granularidad mensual en la
implementación observada; cambiar el día del mismo mes no equivale a una nueva
consulta. El script realiza las peticiones requeridas de forma secuencial, sin
pausas artificiales ni reintentos automáticos. Ante un 429, detén los intentos:
repetir consultas puede prolongar el bloqueo y el cooldown exacto no está
confirmado.

Para un rango explícito de solo consumo, incluyendo varios meses:

```powershell
uv run python -m scripts.validate_live_apis --consumption-only --start-date YYYY-MM-DD --end-date YYYY-MM-DD
```

La opción `--save-sanitized PATH` crea un archivo nuevo con lecturas
normalizadas del rango. Aunque no incluya CUPS, credenciales o respuesta cruda,
las lecturas siguen siendo datos privados: guarda el archivo fuera del
repositorio y no lo compartas.

## Validación manual de CNMC

CNMC recibe información del suministro y su curva; una llamada es una
transferencia externa de datos. El flujo normal de Home Assistant requiere
opt-in por entrada y pulsar el botón. El validador local es una herramienta
separada, requiere `--send-cnmc` y una confirmación escrita local antes de
enviar. Su ruta que consulta Datadis acepta dos días consecutivos:

```powershell
uv run python -m scripts.validate_live_apis --send-cnmc --start-date YYYY-MM-DD --end-date YYYY-MM-DD
```

El comando también consulta Datadis antes de llegar al paso CNMC y puede
detenerse por un rate limit; no supongas que CNMC fue llamado si el proceso
falló antes de la confirmación. No usarlo para reintentos automáticos ni CI.
Para revisar localmente una exportación sin hacer llamadas a Datadis ni CNMC,
ejecuta:

```powershell
uv run python -m scripts.validate_live_apis --inspect-sanitized "$env:LOCALAPPDATA\datadis-history-2025-01.json"
```

La inspección informa el esquema y período, verifica que las etiquetas de fin
de origen correspondan a los inicios normalizados y resume cobertura esperada,
huecos, duplicados, horas irresueltas y calidad. También indica si la curva
cumple los requisitos de CNMC; las lecturas no medidas se muestran como
advertencias, sin intentar enviarlas.

Para reutilizar una exportación saneada en la simulación CNMC sin consultar
Datadis, ejecuta:

```powershell
uv run python -m scripts.validate_live_apis --sanitized-input "$env:LOCALAPPDATA\datadis-history-2025-07.json" --send-cnmc
```

El validador escribe y solo acepta `schema_version=3`: `timestamp`,
`local_date` y `local_time` son el inicio normalizado; `source_date` y
`source_time` conservan las etiquetas de fin recibidas de Datadis. Este modo
permite reutilizar períodos mayores de dos días. Comprueba la zona, las marcas
horarias y la cobertura completa antes de enviar. Pide localmente CUPS, código
postal y las dos potencias contratadas mediante entrada oculta. La exportación
sigue conteniendo lecturas privadas: no la compartas ni la añadas al
repositorio. Revisa el resumen de datos que recibirá CNMC y confirma
escribiendo `SUBMIT-CNMC`; cancelar no hace ninguna petición al simulador. El
estado actualizado de la última ejecución está en el
[registro de validación](project/validation-log.md).

## Cierre de una iteración

Después de cada iteración de implementación, revisar y aplicar
[`.agents/skills/doc-consolidation/SKILL.md`](../.agents/skills/doc-consolidation/SKILL.md).
Actualizar solo la documentación afectada: guías de usuario (español e inglés),
arquitectura/desarrollo, roadmap, ADRs o compatibilidad. Si no hace falta
cambiar documentos, declarar esa revisión en el resumen de la iteración; no
crear ADR para cada detalle menor.
