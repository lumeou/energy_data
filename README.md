# Energy Data

Energy Data is an experimental Home Assistant integration for electricity
supply history and tariff-cost estimates. Datadis is the initial provider;
provider data acquisition and economic calculations are separate concerns.
The product target is to expose provider-backed measurements and historical
estimates for each configured tariff profile, across all locally stored data
and the maximum backfill each provider allows.

> Datadis currently relies on private, undocumented endpoints. Availability
> and behavior are not guaranteed. Cost results are estimates, not invoices.
> CNMC simulation is optional and requires an explicit user action.

## Documentation

- [User guide (English)](docs/user-guide.en.md)
- [Guía de usuario (español)](docs/user-guide.es.md)
- [Architecture](docs/architecture.md)
- [Development guide](docs/development.md)
- [Technical references](docs/references.md)
- [Project roadmap and acceptance gates](docs/project/roadmap.md)
- [Sanitized validation log](docs/project/validation-log.md)
- [Architecture and product decisions (ADRs)](docs/decisions/README.md)
- [Version compatibility](VERSIONS.md)

No release is published to HACS yet. See the user guide for development
installation and configuration, and the development guide for tests and
optional local validation.

---

# Energy Data (español)

Energy Data es una integración experimental de Home Assistant para consultar
el histórico del suministro eléctrico y estimar costes tarifarios. Datadis es
el primer proveedor. La adquisición de datos y el cálculo económico son
responsabilidades separadas. El objetivo es exponer medidas y estimaciones
históricas para cada perfil tarifario configurado, para todo lo almacenado
localmente y el máximo backfill que permita cada proveedor.

> Datadis usa actualmente endpoints privados y no documentados. No se
> garantizan su disponibilidad ni su comportamiento. Los costes son
> estimaciones, no facturas. La simulación CNMC es opcional y requiere una
> acción explícita del usuario.

## Documentación

- [Guía de usuario en español](docs/user-guide.es.md)
- [User guide in English](docs/user-guide.en.md)
- [Arquitectura](docs/architecture.md)
- [Guía de desarrollo](docs/development.md)
- [Referencias técnicas](docs/references.md)
- [Hoja de ruta y criterios de aceptación](docs/project/roadmap.md)
- [Registro saneado de validaciones](docs/project/validation-log.md)
- [Decisiones de arquitectura y producto (ADR)](docs/decisions/README.md)
- [Compatibilidad de versiones](VERSIONS.md)

Todavía no hay una release publicada en HACS. Consulta la guía de usuario para
la instalación de desarrollo y configuración, y la guía de desarrollo para las
pruebas y validaciones locales opcionales.
