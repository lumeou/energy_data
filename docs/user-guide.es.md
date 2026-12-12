# Guía de usuario de Energy Data

Energy Data es una integración experimental de Home Assistant. Importa datos
del suministro eléctrico desde Datadis y estima costes a partir de sensores
tarifarios que seleccionas.

> **Importante:** el acceso actual a Datadis usa endpoints privados y no
> documentados. No se garantizan su disponibilidad, campos, límites ni
> condiciones. Los costes son estimaciones, no facturas. Consulta el
> [estado del proyecto](project/roadmap.md).

## Instalación

Todavía no hay una release disponible en HACS. Para instalarla durante el
desarrollo, copia `custom_components/energy_data` en el directorio
`custom_components` de tu configuración de Home Assistant, reinicia Home
Assistant y añade **Energy Data** desde **Ajustes → Dispositivos y servicios**.

## Retirar la integración

Para quitar un suministro, abre **Ajustes → Dispositivos y servicios**, entra
en **Energy Data** y, junto a la entrada de ese suministro, selecciona **⋮ →
Eliminar** y confirma. Home Assistant elimina sus dispositivos y entidades;
Energy Data también borra la caché local de sincronización de esa entrada.
Repite el proceso para cada suministro que quieras retirar.

Si la instalaste copiando los archivos, elimina `custom_components/energy_data`
de la configuración de Home Assistant después de retirar todas las entradas y
reinicia Home Assistant.

## Configurar un suministro

1. Introduce el usuario y la contraseña de Datadis en el formulario de Home
   Assistant. No incluyas credenciales en registros, incidencias, diagnósticos
   ni datos de prueba.
2. Selecciona uno de los suministros devueltos por Datadis. Cada entrada
   representa un CUPS; crea una entrada separada para cada suministro.
3. Abre **Configurar** en la entrada para editar el perfil tarifario principal,
   añadir perfiles independientes y, por separado, decidir si habilitas la
   estimación CNMC.

La integración actualiza los datos del proveedor diariamente. Datadis puede
publicar las lecturas con retraso y la disponibilidad puede variar según la
distribuidora. Los valores ausentes no se interpretan como cero.

## Configurar perfiles de tarifa

Cada perfil es una colección nombrada de sensores de Home Assistant que se
calcula de forma independiente. El perfil principal conserva las opciones
existentes; desde **Gestionar perfiles de tarifa** puedes añadir, editar o
eliminar otros perfiles. Cada uno requiere su propio sensor de precio horario
y puede representar PVPC, una oferta de mercado libre u otro escenario. La
integración no asigna tipos ni limita cuántos perfiles se crean.

Para cada perfil, selecciona entidades sensor con histórico horario en
Recorder. Se valida su disponibilidad, valor numérico, clase `measurement` y
unidad esperada. Para cada lectura se usa el histórico de la hora
correspondiente; el estado actual del sensor no se aplica retroactivamente.

| Entrada | Unidad | Notas |
|---|---|---|
| Precio de energía | `€/kWh` | Necesario para calcular una tarifa de mercado configurada. |
| Coste total diario de potencia | `€/día` | Opcional; debe combinar todos los periodos de potencia. |
| Alquiler del contador | `€/día` | Opcional. |
| Financiación del bono social | `€/día` | Entrada fija opcional. |
| Impuesto eléctrico e IVA | `%` | Tipos impositivos opcionales. |
| Compensación de excedentes | `€/kWh` | Precio opcional para la energía exportada. |

Cada perfil puede tener cualquier cantidad de cargos adicionales propios.
Asigna un nombre único dentro del perfil, selecciona un sensor histórico y
elige una base:

- **Por kWh:** la tarifa horaria del sensor se multiplica por el consumo de
  esa hora.
- **Por día:** el importe diario se reparte entre las horas reales del día
  local, incluidos los días de 23 o 25 horas por cambio horario.

Para cada cargo adicional, decide si forma parte de la base del impuesto
eléctrico. Todos los cargos adicionales configurados se incluyen en la base
del IVA. En el sensor de un cargo, tanto un valor ausente como un cero indican
que no se aplica en ese intervalo; un cargo puede tener valor solo durante
parte del período sin volverlo incompleto. La ausencia de histórico en otras
entradas requeridas, como el precio de energía, sí deja el día incompleto. No
configures el mismo concepto a la vez como entrada fija y como cargo adicional.

Una entrada opcional sin configurar se excluye de la estimación. Por tanto, el
estado de cobertura **completa** significa que están completos los datos de las
entradas seleccionadas, no que se representen todos los conceptos de una
factura. El cálculo es una estimación y puede no reproducir los redondeos o el
tratamiento fiscal de la factura.

La proyección del mes actual extrapola la media de los días con cobertura
completa al número de días naturales del mes. No es una previsión estacional ni
anual. Si cambias la configuración de un cargo, su base y tratamiento fiscal
actuales se usan al recalcular el histórico guardado; los cambios de
configuración no tienen fecha de vigencia. Usa el histórico del sensor
seleccionado para representar cuándo se aplica el cargo: tanto la ausencia de
valor como un cero significan que no se repercute en ese intervalo.

Para precios PVPC españoles puedes usar la integración oficial de Home
Assistant [Spain electricity hourly pricing](https://www.home-assistant.io/integrations/pvpc_hourly_pricing/).
Energy Data acepta sensores genéricos compatibles; no requiere ni detecta
`energy_periods` ni esa integración PVPC.

## Entidades y estadísticas

La integración crea sensores para consumo, excedentes, generación,
autoconsumo, demanda máxima, calidad de datos, hora de sincronización y
resúmenes mensuales de costes. Los sensores de coste tarifario se exponen por
perfil y su nombre incluye el perfil; los perfiles adicionales reciben
entidades propias para cada cargo. Recorder también recibe estadísticas
horarias de consumo medido, exportación y autoconsumo cuando Datadis proporciona
el valor y el instante es inequívoco. Un valor ausente no se convierte en cero;
las lecturas estimadas o con tiempo irresoluble se excluyen.

Estas series son estadísticas externas, no el historial de estados de los
sensores «Último consumo horario», «Última exportación» o «Último
autoconsumo». Sus IDs siguen el formato
`energy_data:<hash_del_suministro>_consumption`,
`energy_data:<hash_del_suministro>_export` y
`energy_data:<hash_del_suministro>_self_consumption`. Selecciona esos IDs en
una tarjeta **Statistics graph** para graficar el histórico horario. El ID
puede no tener puntos si el proveedor no entregó valores para esa magnitud.

La acción de respuesta `energy_data.get_historical_costs` devuelve filas para
consultas horarias, diarias o mensuales y puede usarse desde una automatización
con `response_variable`. Selecciona la entrada y el perfil en la acción. Las
consultas horarias requieren `start_date` y `end_date`; son fechas locales
inclusivas. Las consultas diarias y mensuales sin fechas abarcan todo el
histórico local disponible. Cada perfil incluye su `statistic_id` de Recorder
y filas con consumo, coste y cobertura. Puedes usar ese ID importado en las
tarjetas estándar de estadísticas de Home Assistant. Si falta cobertura
completa, el importe total `cost_eur` es `null`; `complete_days_cost_eur` es
solo el subtotal de días completos y no debe interpretarse como el total del
período.

El botón de sincronización solicita una actualización al proveedor. El botón
de reproceso recalcula estadísticas con lecturas guardadas localmente e
históricos de Recorder, sin contactar con Datadis. Si alguna acción falla,
Home Assistant muestra el error en lugar de tratarla como completada.

Al iniciar o recargar Home Assistant, si ya existe un Store local, la
integración presenta esos datos sin contactar con Datadis. La siguiente
actualización se hará en el ciclo diario o al pulsar **Sincronizar ahora**.
Una entrada nueva sin Store sí necesita una carga inicial; si solo hay una
caché parcial, el sensor de última sincronización puede quedar desconocido
hasta que una actualización termine correctamente.

El botón **Forzar resincronización completa** vuelve a solicitar a Datadis el
histórico disponible para contratos, consumo y demanda máxima. Puede generar
muchas consultas y recibir HTTP 429; no lo pulses repetidamente tras un 429.
La caché y los cursores solo se sustituyen cuando todas las consultas terminan
correctamente; si falla alguna, se conserva el estado anterior completo. La
integración no guarda respuestas crudas. Si falla la resincronización, las
entidades siguen mostrando la última caché válida y el botón comunica el error;
eso no significa que la resincronización se haya completado.

Solo las lecturas marcadas como reales y con un instante inequívoco se
importan en las estadísticas de largo plazo de datos medidos. Las lecturas
estimadas y las horas cuyo inicio no pueda resolverse por DST no se convierten
en medidas. Una comparación autorizada confirmó en una muestra que Datadis
etiqueta el fin del intervalo: `01:00` corresponde al período iniciado a
`00:00`, y el cierre del día puede aparecer como `00:00` en la API o `24:00`
en la descarga web. Energy Data convierte esa etiqueta al inicio real del
intervalo para alinear consumo, precios y estadísticas. `timestamp`,
`local_date` y `local_time` representan ese inicio; `source_date` y
`source_time`, en las exportaciones saneadas, conservan la etiqueta de origen.
La comprobación cubre una muestra y suministro, no es un contrato oficial ni
garantiza el comportamiento de otras distribuidoras.

Antes de añadir las estadísticas de Datadis al panel Energy, comprueba que
otra fuente como Envoy no esté informando ya la misma importación de red; de lo
contrario, la energía podría contabilizarse dos veces.

## Estimación CNMC y envío de datos

La simulación PVPC de CNMC está desactivada por defecto y se configura por
suministro, de forma independiente de los perfiles tarifarios. Habilitar la
opción deja disponible el botón; las peticiones solo se realizan al pulsarlo.
La acción calcula cada mes natural cerrado con consumo horario medido completo
y un contrato fechado que cubra el mes entero y aporte ambas potencias. Omite
los meses sin ese contrato, incluidos los que tienen un cambio de contrato
dentro del mes. No calcula el mes en curso ni completa huecos con ceros. El
sensor CNMC muestra el resultado del último mes calculado y Recorder mantiene
una estadística PVPC mensual independiente de `_tariff_cost`, con sufijo
`_cnmc_pvpc_total`. Al volver a pulsar el botón se recalculan y reemplazan los
meses anteriores. Tras una ejecución correcta, el registro INFO del coordinador
indica cuántos meses se calcularon; no incluye importes ni datos de consumo.
Home Assistant oculta INFO por defecto:
para verlo, usa `logger.set_level` con
`custom_components.energy_data.coordinator: info`.

La petición usa la curva horaria de consumo medido y envía el autoconsumo como
desactivado, con energía y potencia de autoconsumo a cero. No se envían las
lecturas `selfConsumptionEnergyKWh` ni la energía exportada: la semántica de
los campos solares de esta ruta CNMC no está verificada y los valores de
autoconsumo de Datadis observados hasta ahora coinciden con la energía vertida.
El dato y la estadística de Datadis siguen disponibles, pero no se usan en esta
simulación. El resultado PVPC no incluye compensación de excedentes ni compara
ofertas libres; configura los sensores tarifarios correspondientes para una
estimación independiente de tu tarifa.

No habilites esta función si no aceptas esa transferencia. El contrato del
servicio, el significado de los resultados y su política de retención no se
han verificado de forma independiente. El resultado CNMC es una simulación
PVPC separada; no es el cálculo de tarifa configurada ni una comparación de
ofertas comerciales arbitrarias. Puede ejecutarse una petición externa por
cada mes completo disponible; no se ejecuta durante la sincronización normal.

## Resolución de problemas

- **Falla la autenticación:** revisa las credenciales guardadas y utiliza el
  flujo de reautenticación de Home Assistant si aparece.
- **Límite de consultas / HTTP 429:** detén los reintentos manuales. Los límites
  y el tiempo de espera exactos de Datadis no están confirmados; repetir
  consultas puede prolongar el bloqueo. Los recursos obtenidos se guardan por
  separado, pero una petición rechazada no proporciona datos parciales que se
  puedan reanudar. Si el 429 ocurre durante una resincronización completa, se
  conserva y sigue mostrando la última caché válida, y el botón informa del
  fallo.
- **Cobertura tarifaria parcial:** comprueba unidad, clase `measurement` e
  histórico horario de Recorder para cada sensor seleccionado. El estado
  actual no sustituye al histórico ausente.
- **Botón CNMC no disponible:** habilita CNMC en las opciones de esa entrada.
  La acción necesita al menos un mes natural cerrado con curva medida horaria
  completa y un contrato fechado que cubra el mes entero.
- **Falta un instante:** la etiqueta de origen puede ser ambigua. Energy Data
  no adivina la hora; esto puede reducir las estadísticas o impedir CNMC.

Para conocer el estado de desarrollo, las validaciones conocidas y el trabajo
pendiente, consulta la [hoja de ruta](project/roadmap.md) y el
[registro de validación](project/validation-log.md).
