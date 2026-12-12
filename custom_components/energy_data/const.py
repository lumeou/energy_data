"""Constants for Energy Data."""

from datetime import timedelta

DOMAIN = "energy_data"
UPDATE_INTERVAL = timedelta(days=1)
SYNC_OVERLAP = timedelta(days=3)
STORE_VERSION = 1

CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_CUPS = "cups"
CONF_DISTRIBUTOR_CODE = "distributor_code"
CONF_POINT_TYPE = "point_type"
OPT_ENERGY_PRICE_ENTITY = "energy_price_entity"
OPT_POWER_CHARGE_ENTITY = "power_charge_entity"
LEGACY_OPT_POWER_PRICE_P1_ENTITY = "power_price_p1_entity"
LEGACY_OPT_POWER_PRICE_P2_ENTITY = "power_price_p2_entity"
OPT_METER_RENT_ENTITY = "meter_rent_entity"
OPT_SOCIAL_BONUS_ENTITY = "social_bonus_entity"
OPT_ADDITIONAL_CHARGES = "additional_charges"
OPT_ELECTRICITY_TAX_ENTITY = "electricity_tax_entity"
OPT_VAT_ENTITY = "vat_entity"
OPT_EXPORT_COMPENSATION_ENTITY = "export_compensation_entity"
OPT_TARIFF_PROFILE_NAME = "tariff_profile_name"
OPT_TARIFF_PROFILES = "tariff_profiles"
OPT_CNMC_ENABLED = "cnmc_enabled"
OPT_CNMC_POSTAL_CODE = "cnmc_postal_code"
OPT_CNMC_AUTOCONSUMPTION = "cnmc_autoconsumption"
OPT_CNMC_PV_POWER_KW = "cnmc_pv_power_kw"
OPT_CNMC_PV_INSTALLATION_DATE = "cnmc_pv_installation_date"

ATTRIBUTION = "Data provided by Datadis"
