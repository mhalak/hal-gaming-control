# Device discovery and entity ownership

HAL Gaming Control uses one entity ownership model independent of the global Home Assistant MQTT discovery setting.

- Install the HAL integration and configure the shared HA MQTT connection.
- The Windows agent publishes retained metadata at `SmartHouse/Gaming/<device_id>/discovery`. Add the integration manually if HA does not offer the PC automatically.
- HAL creates all gaming, diagnostic and supported action entities. The agent sends Unified v3 telemetry on `state/telemetry`.
- Global MQTT discovery can remain enabled or disabled for other products.

## Upgrade from native MQTT discovery

Update the Windows agents first so they stop advertising native MQTT entities and clear their exact former retained configuration topics. Then update HAL. Existing HAL entity IDs, configuration, gaming budgets, journals and Recorder data are unchanged. No history transfer or Recorder edits are performed. Users who previously used native-only Uptime or action buttons should update any dashboard or automation references to the HAL-owned entities. Old Uptime history may remain under its former entity ID. Never delete unrelated MQTT retained messages or historical data.

See [MQTT setup](mqtt_setup.md) and [HA integration](ha_integration.md).
