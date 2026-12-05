"""Shared Home Assistant fixtures for integration-level tests."""

import pytest
from homeassistant import loader
from homeassistant.config_entries import ConfigEntries
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry, entity_registry
from homeassistant.setup import async_setup_component


@pytest.fixture
async def hass(tmp_path):
    """Create the minimum Home Assistant runtime needed by integration tests."""
    instance = HomeAssistant(str(tmp_path))
    loader.async_setup(instance)
    instance.config_entries = ConfigEntries(instance, {})
    await instance.config_entries.async_initialize()
    instance.config.components.add("recorder")
    await async_setup_component(instance, "homeassistant", {})
    await async_setup_component(instance, "sensor", {})
    await async_setup_component(instance, "button", {})
    device_registry.async_setup(instance)
    await device_registry.async_load(instance, load_empty=True)
    await entity_registry.async_load(instance, load_empty=True)
    yield instance
    await instance.async_stop(force=True)
