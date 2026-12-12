# Version compatibility

| Component | Supported baseline | Notes |
|---|---:|---|
| Home Assistant | 2026.11.3 | Development baseline used for compatibility checks; not a certification of other versions. |
| Python | 3.14.2+ | Required by Home Assistant 2026.11.3; development environment verified with Python 3.14.7. |
| Datadis private API | Experimental | No official compatibility guarantee; endpoint behavior must be revalidated manually. |
| Recorder history and statistics | 2026.11.3 | Historical tariff inputs use `statistics_during_period`; tariff-cost statistics use `async_add_external_statistics` and are cleared for recalculation with `async_clear_statistics`. These are internal APIs and must be rechecked on HA upgrades. |

Home Assistant 2026.12.0 has not yet been validated and is not included in the
supported baseline. See the [roadmap](docs/project/roadmap.md) for compatibility
work.

No released entity or statistic identifiers exist yet. The initial statistic
identifier is based on a stable hash of the CUPS. Any identity change after
release requires a migration strategy.
