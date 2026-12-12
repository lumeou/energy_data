# Energy Data user guide

Energy Data is an experimental custom integration for Home Assistant. It
imports electricity-supply data from Datadis and estimates costs from tariff
entities you select.

> **Important:** Datadis access currently uses private, undocumented endpoints.
> Availability, fields, limits and terms are not guaranteed. Cost results are
> estimates, not invoices. See [the project status](project/roadmap.md).

## Install

No release is available through HACS yet. For a development installation, copy
`custom_components/energy_data` into the `custom_components` directory of your
Home Assistant configuration, restart Home Assistant, then add **Energy Data**
from **Settings → Devices & services**.

## Remove the integration

To remove a supply, open **Settings → Devices & services**, open **Energy
Data**, then select **⋮ → Delete** next to that supply's entry and confirm.
Home Assistant removes its devices and entities; Energy Data also deletes that
entry's local synchronization cache. Repeat for each supply you want to remove.

If you installed the integration by copying its files, remove
`custom_components/energy_data` from your Home Assistant configuration after
removing all entries, then restart Home Assistant.

## Configure a supply

1. Enter your Datadis username and password in the Home Assistant form. Do not
   place credentials in logs, issue reports, diagnostics or test data.
2. Select one of the supplies returned by Datadis. Each config entry represents
   one CUPS; create another entry for each additional supply.
3. Open the entry's **Configure** screen to edit the default tariff profile,
   add independent profiles and, separately, decide whether to enable the
   CNMC estimate.

The integration refreshes provider data daily. Datadis may publish readings
with a delay, and data availability can differ by distributor. Missing values
are not treated as zero.

## Configure tariff profiles

Each profile is a named collection of Home Assistant sensors calculated
independently. The default profile preserves existing options; use **Manage
tariff profiles** to add, edit or remove other profiles. Each profile needs
its own hourly energy-price sensor and can represent PVPC, a market offer or
another scenario. The integration does not classify profiles or limit their
number.

For each profile, select Home Assistant sensor entities with hourly Recorder
history. Inputs are validated for availability, numeric value, `measurement`
state class and expected unit. The integration uses historical statistics for
the reading time; it does not apply the sensor's current state to past
consumption.

| Input | Unit | Notes |
|---|---|---|
| Energy price | `€/kWh` | Required to calculate a configured market tariff. |
| Total daily power charge | `€/day` | Optional; the value must already combine all power periods. |
| Meter rent | `€/day` | Optional. |
| Social-bonus funding | `€/day` | Optional fixed input. |
| Electricity tax and VAT | `%` | Optional tax rates. |
| Export compensation | `€/kWh` | Optional price for exported energy. |

Each profile can have any number of its own additional charges. Give each a
name that is unique within that profile, select a historical sensor, and
choose a basis:

- **Per kWh:** the sensor's hourly rate is multiplied by hourly consumption.
- **Per day:** the daily amount is divided among the actual hours in that
  local day, including 23- or 25-hour daylight-saving days.

For each additional charge, choose whether it is included in the electricity
tax base. All configured additional charges are included in the VAT base.
For a charge sensor, both a missing value and a recorded zero mean that the
charge does not apply to that interval; a charge can have values for only part
of a billing period without making it incomplete. Missing history for other
required inputs, such as energy price, still makes the day incomplete. Do not
configure the same bill item both as a fixed input and as an additional charge.

An unconfigured optional input is excluded from the estimate. A **complete**
coverage status therefore means complete for the selected inputs, not that
every item on a supplier invoice is represented. The calculation is an
estimate and may not reproduce invoice rounding or tax treatment.

The current-month projection extrapolates the average of fully covered days
to the number of calendar days in that month. It is not a seasonal or
annual forecast. If you change a charge's configuration, its current basis and
tax settings are used when recalculating stored history; configuration changes
are not effective-dated. Use the selected sensor's own history to represent
when a charge applies: both a missing value and zero mean no charge for that
interval.

For Spanish PVPC price sensors, you may use Home Assistant's official
[Spain electricity hourly pricing integration](https://www.home-assistant.io/integrations/pvpc_hourly_pricing/).
Energy Data accepts compatible generic sensors; it does not require or detect
`energy_periods` or the PVPC integration.

## Entities and statistics

The integration creates sensors for available consumption, export, generation,
self-consumption, maximum demand, data quality, synchronization time and
monthly cost summaries. Tariff-cost sensors are exposed per profile and their
names include the profile; additional profiles also get their own entities
for each charge. Recorder also receives hourly statistics for measured
consumption, export and self-consumption when Datadis provides a value and the
timestamp is unambiguous. Missing values are not converted to zero; estimated
readings and unresolved times are excluded.

These are external statistics, not the state history of the **Latest hourly
consumption**, **Latest export** or **Latest self-consumption** sensors. Their
IDs follow the format `energy_data:<supply_hash>_consumption`,
`energy_data:<supply_hash>_export` and
`energy_data:<supply_hash>_self_consumption`. Select those IDs in a
**Statistics graph** card to plot hourly history. An ID may have no points if
the provider did not return values for that measurement.

The `energy_data.get_historical_costs` response action returns rows at hourly,
daily or monthly granularity and can be used in an automation with a
`response_variable`. Select the config entry and profile in the action. Hourly
queries require both `start_date` and `end_date`; these are inclusive local
dates. Daily and monthly queries without dates cover all available local
history. Each profile includes its Recorder `statistic_id` and rows with
consumption, cost and coverage. Use the imported statistic ID with Home
Assistant's built-in statistics cards. If coverage is incomplete, total
`cost_eur` is `null`; `complete_days_cost_eur` is only the subtotal for
complete days and must not be treated as the period total.

A synchronize button requests a provider update. A reprocess button
recalculates statistics from locally stored readings and Recorder prices
without contacting Datadis. If an action fails, Home Assistant reports the
error instead of treating it as successful.

On Home Assistant startup or reload, if a local Store already exists, the
integration serves that cache without contacting Datadis. The next update runs
on the daily schedule or when **Synchronize now** is pressed. A new entry with
no Store still needs an initial fetch; with only a partial cache, the last-sync
sensor may remain unknown until an update succeeds.

The **Force full synchronization** button requests the available history for
contracts, consumption and maximum demand again. This can generate many
requests and may receive HTTP 429; do not press it repeatedly after a 429.
The cache and cursors are replaced only after all requests succeed; if any
request fails, the complete previous state is kept. If the full synchronization
fails, entities keep showing the last valid cache and the button reports the
error; this does not mean synchronization completed. The integration does not
store raw responses.

Only readings labelled as measured and with an unambiguous timestamp are
imported into the measured long-term statistics. Estimated readings and
interval starts that cannot be resolved during DST are not converted into
measured values. An authorized comparison confirmed in one sample that Datadis
labels the interval end: `01:00` corresponds to the period starting at
`00:00`, and the day close may appear as `00:00` in the API or `24:00` in the
web download. Energy Data converts that label to the actual interval start so
consumption aligns with prices and statistics. `timestamp`, `local_date`, and
`local_time` represent that start; `source_date` and `source_time` in sanitized
exports preserve the source label. This evidence covers one sample and supply;
it is not an official API contract or a guarantee for other distributors.

Before adding Datadis statistics to the Home Assistant Energy dashboard, check
that another source such as Envoy is not already reporting the same grid
import; otherwise the energy may be counted twice.

## CNMC estimate and data sharing

CNMC PVPC simulation is disabled by default and configured separately for each
supply, independently from tariff profiles. Enabling the option makes its
button available; requests are made only when you press it. The action
calculates each closed calendar month with a complete measured hourly curve
and one dated contract covering the whole month with both power values. Months
without that contract, including months with a mid-month contract change, are
skipped. It does not calculate the current month or fill gaps with zeroes. The
CNMC sensor shows the latest calculated month, and Recorder keeps a separate
monthly PVPC statistic distinct from `_tariff_cost`, with the
`_cnmc_pvpc_total` suffix. Pressing the button again recalculates and replaces
the previous monthly results. After a successful run, the coordinator's INFO
log reports the number of months calculated; it does not include costs or
consumption data. Home Assistant hides INFO by default; to see it, use
`logger.set_level` with
`custom_components.energy_data.coordinator: info`.

The request uses the measured hourly consumption curve and sends
self-consumption as disabled, with self-consumption energy and power set to
zero. The `selfConsumptionEnergyKWh` readings and exported energy are not sent:
the semantics of the solar fields on this CNMC route are unverified, and
Datadis self-consumption values observed so far have matched exported energy.
Datadis values and statistics remain available but are not used in this
simulation. The PVPC result does not include export compensation or compare
free-market offers; configure the relevant tariff sensors for a separate
estimate of your tariff.

Do not enable this feature unless you agree to that transfer. The service
contract, result semantics and retention behavior have not been independently
verified. The CNMC result is a separate PVPC simulation; it is not the
configured-tariff estimate or a comparison of arbitrary market offers. The
action may send one external request per available complete month; it does not
run during normal synchronization.

## Troubleshooting

- **Authentication fails:** check the credentials in the config entry and use
  Home Assistant's reauthentication flow if prompted.
- **Rate limit / HTTP 429:** stop manual retries. Datadis's exact limits and
  cooldown are not confirmed; repeated requests may prolong the interruption.
  Successful resources are retained independently, but a rejected request
  itself has no partial response to resume. If a 429 occurs during a full
  synchronization, the last valid cache remains available and the button
  reports the failure.
- **Tariff coverage is partial:** confirm each configured sensor has the
  expected unit, `measurement` state class and hourly Recorder history for the
  period. The current sensor state is not a substitute for missing history.
- **CNMC button is unavailable:** enable CNMC in that entry's options. A
  simulation needs at least one closed calendar month with a complete measured
  hourly curve and a dated contract covering the full month.
- **A timestamp is missing:** the source label may be ambiguous. Energy Data
  does not guess the instant; this may reduce statistics or block CNMC.

For development status, known validation results and unresolved tasks, see the
[roadmap](project/roadmap.md) and [validation log](project/validation-log.md).
