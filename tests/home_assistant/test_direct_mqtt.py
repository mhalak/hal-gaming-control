"""Runtime regressions for HAL-owned entities and MQTT subscription callbacks."""
import json
from pathlib import Path
from time import time
from unittest.mock import AsyncMock, patch
import pytest

from homeassistant.components import mqtt
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_mqtt_message

from custom_components.hal_gaming_control.const import DOMAIN

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("recorder_mock")]

# The MQTT mock itself leaves its periodic housekeeping timer (same fixture as the onboarding tests).
@pytest.fixture
def expected_lingering_timers():
    return True

DATA = {"device_id":"pc1","name":"Desktop Test","protocol_version":1,
        "games":["Roblox"],"actions":["terminate_game","lock_pc"]}
ROOT = "SmartHouse/Gaming/pc1"

V3_CONTRACT = (Path(__file__).resolve().parents[1] / "contracts" / "v3"
               / "telemetry-foreground.json")


def v3(device="pc1", seq=1, *, process="RobloxPlayerBeta.exe",
       state="foreground", epoch="a" * 32):
    """Use the same immutable MQTT v3 envelope as the Windows publisher tests."""
    packet = json.loads(V3_CONTRACT.read_text(encoding="utf-8"))
    packet.update(device_id=device, sequence=seq, epoch=epoch, observed_at=time())
    packet["foreground"].update(
        state=state, process=process if state == "foreground" else None,
        signature=None, sample_age_ms=0)
    packet["display"].update(
        state="unknown", event_epoch=None, event_sequence=None,
        event_age_ms=None, sample_age_ms=None)
    packet["system"].update(uptime_seconds=100, agent_version="0.4.0")
    raw = json.dumps(packet)
    from custom_components.hal_gaming_control.unified_telemetry import decode_telemetry
    assert decode_telemetry(raw, device, retained=False, wall_now=time())["version"] == 3
    return raw


def discovery_v3(device="pc1", games=None, name=None):
    # Keep discovery metadata stable during telemetry tests; a changed device
    # title or games catalogue intentionally causes an HA config-entry reload.
    return json.dumps(DATA | {"device_id": device,
                               "name": DATA["name"] if name is None else name,
                               "unified_telemetry_protocol": 3,
                               "games": DATA["games"] if games is None else games})


async def test_scoped_entities_and_safe_controls(hass, enable_custom_integrations, mqtt_mock):
    entry = MockConfigEntry(domain=DOMAIN, title=DATA["name"], unique_id="pc1", data=DATA)
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    legacy = [registry.async_get_or_create(platform, DOMAIN, "pc1_"+key, config_entry=entry).entity_id
              for platform, key in [("sensor","played_daily"), ("sensor","remaining_weekly"),
                                    ("sensor","played_game_0123456789abcdef"),
                                    ("sensor","restriction"), ("binary_sensor","allowed")]]
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    keys = {"uptime":"sensor", "lock_pc":"button"}
    assert registry.async_get_entity_id("button", DOMAIN, "pc1_terminate_game") is None
    assert registry.async_get_entity_id("button", DOMAIN, "pc1_terminate_tracked_game") is not None
    ids = {key:registry.async_get_entity_id(platform, DOMAIN, "pc1_"+key) for key,platform in keys.items()}
    assert all(ids.values())
    assert all(registry.async_get(eid) is None for eid in legacy)
    owned = er.async_entries_for_config_entry(registry, entry.entry_id)
    assert {e.unique_id for e in owned if e.entity_id.split(".")[0] in ("sensor","binary_sensor")} == {"pc1_uptime","pc1_daily_budget_remaining","pc1_weekly_budget_remaining","pc1_gaming_budget_remaining","pc1_agent_version","pc1_integration_version","pc1_active_game","pc1_gaming_time_daily","pc1_gaming_time_weekly", "pc1_gaming_time_display_daily", "pc1_gaming_time_display_weekly", "pc1_gaming_restriction", "pc1_error_state"}
    error_id = registry.async_get_entity_id("sensor", DOMAIN, "pc1_error_state")
    assert registry.async_get(error_id).entity_category.value == "diagnostic"
    assert registry.async_get(error_id).device_id == registry.async_get(ids["uptime"]).device_id
    assert hass.states.get(error_id).state != "unavailable"
    for old_key, old_domain in (("current_game", "sensor"), ("in_game", "binary_sensor"),
                                ("gaming_active", "binary_sensor")):
        assert registry.async_get_entity_id(old_domain, DOMAIN, "pc1_" + old_key) is None
    assert all(registry.async_get_entity_id(platform, "mqtt", "smarthouse_gaming_pc1_"+key) is None for key,platform in keys.items())
    assert len({registry.async_get(eid).device_id for eid in ids.values()}) == 1
    effective_id = registry.async_get_entity_id("sensor", DOMAIN, "pc1_gaming_budget_remaining")
    assert registry.async_get(effective_id).device_id == registry.async_get(ids["uptime"]).device_id
    assert entry.runtime_data.entity_id("sensor","uptime") == ids["uptime"]
    assert entry.runtime_data.options["enabled"] is False
    assert registry.async_get_entity_id("switch",DOMAIN,"pc1_unlimited") is not None
    assert registry.async_get_entity_id("switch",DOMAIN,"pc1_gaming_rules_enabled") is not None
    # Observe actual topic delivery. Nothing should publish on telemetry alone.
    with patch.object(mqtt, "async_publish", new_callable=AsyncMock) as publish:
        for suffix, payload in [("availability", "online"), ("discovery", discovery_v3()),
                                ("state/telemetry", v3()),
                                ("state/uptime", "999999"), ("state/current_game", "Roblox")]:
            async_fire_mqtt_message(hass, ROOT+"/"+suffix, payload)
        await hass.async_block_till_done()
        assert entry.runtime_data.foreground.v3_capable is True
        assert entry.runtime_data.foreground.telemetry_order.received is not None
        assert hass.states.get(ids["uptime"]).state == "0d 0h 1m 40s"
        assert hass.states.get(ids["uptime"]).attributes["uptime_seconds"] == 100
        assert hass.states.get(ids["uptime"]).attributes.get("device_class") is None
        assert hass.states.get(ids["uptime"]).attributes.get("unit_of_measurement") is None
        assert not publish.called
        await hass.services.async_call("button","press",{"entity_id":ids["lock_pc"]},blocking=True)
        publish.assert_awaited_once_with(hass,ROOT+"/command/lock_pc","PRESS",qos=0,retain=False)
        # Legacy discovery cannot recreate the retired direct button.
        async_fire_mqtt_message(hass, ROOT+"/discovery", json.dumps(DATA | {
            "games": [], "actions": ["lock_pc"]}))
        await hass.async_block_till_done()
        assert registry.async_get_entity_id("button", DOMAIN, "pc1_terminate_game") is None
        assert registry.async_get_entity_id("button", DOMAIN, "pc1_terminate_tracked_game") is not None
        assert publish.await_count == 1
        async_fire_mqtt_message(hass, ROOT+"/availability","offline")
        await hass.async_block_till_done()
        assert all(hass.states.get(eid).state == "unavailable" for eid in ids.values())
        assert hass.states.get(error_id).state != "unavailable"
        assert publish.await_count == 1
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize('discovery_enabled', [True, False])
async def test_global_discovery_setting_does_not_change_hal_entities(hass, enable_custom_integrations, mqtt_mock, discovery_enabled):
    entry = MockConfigEntry(domain=DOMAIN,title=DATA["name"],unique_id="pc1",data=DATA)
    entry.add_to_hass(hass)
    mqtt_entry = hass.config_entries.async_entries("mqtt")[0]
    # This tests HAL entity setup under either persisted setting, not a live
    # MQTT reconfiguration. A reload replaces the fixture-owned mock client.
    with patch.object(hass.config_entries, "async_reload", new_callable=AsyncMock):
        hass.config_entries.async_update_entry(
            mqtt_entry, options={**mqtt_entry.options, "discovery": discovery_enabled})
        await hass.async_block_till_done()
    assert mqtt_entry.options["discovery"] is discovery_enabled
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    assert registry.async_get_entity_id("sensor",DOMAIN,"pc1_uptime") is not None
    assert registry.async_get_entity_id("button",DOMAIN,"pc1_lock_pc") is not None
    assert registry.async_get_entity_id("sensor",DOMAIN,"pc1_daily_budget_remaining") is not None
    assert registry.async_get_entity_id("sensor",DOMAIN,"pc1_weekly_budget_remaining") is not None
    assert registry.async_get_entity_id("sensor",DOMAIN,"pc1_gaming_budget_remaining") is not None
    assert registry.async_get_entity_id("switch",DOMAIN,"pc1_unlimited") is not None
    assert registry.async_get_entity_id("switch",DOMAIN,"pc1_gaming_rules_enabled") is not None
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_budget_entities_report_percent_and_keep_history_when_offline(hass, enable_custom_integrations, mqtt_mock):
    entry = MockConfigEntry(domain=DOMAIN, title=DATA["name"], unique_id="pc1",
                            data=DATA, options={"enabled":True,"daily":60,"weekly":300})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    daily = registry.async_get_entity_id("sensor",DOMAIN,"pc1_daily_budget_remaining")
    weekly = registry.async_get_entity_id("sensor",DOMAIN,"pc1_weekly_budget_remaining")
    c = entry.runtime_data
    with patch("custom_components.hal_gaming_control.sensor.dt_util.now", return_value=__import__("datetime").datetime(2026,11,18,12)):
        c.async_set_updated_data({"ready":True,"online":False,"totals":{"daily":900,"weekly":3600}})
        assert float(hass.states.get(daily).state) == 75
        assert float(hass.states.get(weekly).state) == 80
        assert hass.states.get(daily).attributes["unit_of_measurement"] == "%"
        assert hass.states.get(weekly).attributes["unit_of_measurement"] == "%"
        c.async_set_updated_data({"ready":False,"online":False})
        assert hass.states.get(daily).state == "unavailable"
        assert hass.states.get(weekly).state == "unavailable"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_unlimited_switch_persists_without_reload_and_works_offline(hass, enable_custom_integrations, mqtt_mock):
    entry = MockConfigEntry(domain=DOMAIN, title=DATA["name"], unique_id="pc1",
                            data=DATA, options={"enabled":True,"daily":60,"weekend_daily":120,
                                                "weekend_total":90,"unlimited":False})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    c = entry.runtime_data
    registry = er.async_get(hass)
    eid = registry.async_get_entity_id("switch",DOMAIN,"pc1_unlimited")
    assert hass.states.get(eid).state == "off"
    with patch.object(mqtt, "async_publish", new_callable=AsyncMock) as publish:
        for command, expected in [("turn_on",True), ("turn_off",False), ("turn_on",True)]:
            await hass.services.async_call("switch", command, {"entity_id":eid}, blocking=True)
            await hass.async_block_till_done()
            assert entry.runtime_data is c
            assert entry.options["unlimited"] is expected
            assert hass.states.get(eid).state == ("on" if expected else "off")
            assert c.options["daily"] == 60
            assert "weekend_total" not in c.options
        assert not publish.called
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(eid).state == "on"
    assert entry.runtime_data.options["unlimited"]
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_live_budget_controls_and_action_configuration(hass, enable_custom_integrations, mqtt_mock):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    entry = MockConfigEntry(domain=DOMAIN, title=DATA["name"], unique_id="pc1",
                            data=DATA, options={"enabled": True, "daily": 60, "weekly": -1,
                                                "weekend_daily": 120})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    c = entry.runtime_data
    registry = er.async_get(hass)

    def entity(domain, key):
        return registry.async_get_entity_id(domain, DOMAIN, "pc1_" + key)

    daily = entity("number", "daily_budget")
    weekly = entity("number", "weekly_budget")
    weekend = entity("number", "weekend_bonus")
    bonus = entity("button", "add_daily_budget")
    assert all((daily, weekly, weekend, bonus))
    assert entity("number", "daily_limit") is None
    assert entity("number", "weekly_limit") is None
    assert entity("number", "weekend_daily_limit") is None
    assert entity("select", "add_action") is None
    assert entity("select", "remove_action") is None

    state = hass.states.get(daily)
    assert float(state.state) == 60
    assert state.attributes["min"] == -10
    assert state.attributes["max"] == 600
    assert state.attributes["step"] == 10
    assert state.attributes["mode"] == "slider"
    assert hass.states.get(weekly).attributes["min"] == 0
    assert hass.states.get(weekly).attributes["max"] == 4200
    assert hass.states.get(weekly).attributes["step"] == 60
    assert hass.states.get(weekend).attributes["min"] == 0
    assert hass.states.get(weekend).attributes["max"] == 600
    assert hass.states.get(weekend).attributes["step"] == 10
    assert float(hass.states.get(weekend).state) == 0
    assert entry.options["weekly"] == -1

    with patch.object(mqtt, "async_publish", new_callable=AsyncMock) as publish:
        for eid, value in [(daily, 90), (weekly, 4200), (weekend, 180)]:
            await hass.services.async_call("number", "set_value",
                                           {"entity_id": eid, "value": value}, blocking=True)
            await hass.async_block_till_done()
        assert entry.options["daily"] == 90
        assert entry.options["weekly"] == 4200
        assert entry.options["weekend_bonus"] == 180
        assert "weekend_daily" not in entry.options
        # Only daily retains the legacy no-limit notch. Zero is finite for all.
        await hass.services.async_call("number", "set_value",
                                       {"entity_id": daily, "value": -10}, blocking=True)
        await hass.async_block_till_done()
        assert entry.options["daily"] == -1
        for eid, key in [(daily, "daily"), (weekly, "weekly"), (weekend, "weekend_bonus")]:
            await hass.services.async_call("number", "set_value",
                                           {"entity_id": eid, "value": 0}, blocking=True)
            await hass.async_block_till_done()
            assert entry.options[key] == 0

        from custom_components.hal_gaming_control.parent_bonus import parent_smart_grants
        now = datetime(2026, 11, 21, 12, tzinfo=ZoneInfo("Europe/Zagreb"))
        async def verified_refresh():
            c.async_set_updated_data({"ready": True, "online": True, "active_game": "idle",
                                      "active": [], "totals": {"daily": 0, "weekly": 0, "per_game": {}}})
        with patch.object(c, "async_refresh", side_effect=verified_refresh), \
             patch("custom_components.hal_gaming_control.smart_parent_control.dt_util.now", return_value=now):
            for _ in range(2):
                await hass.services.async_call("button", "press",
                                               {"entity_id": bonus}, blocking=True)
                await hass.async_block_till_done()
            active = parent_smart_grants(entry.options, "pc1", now)
            assert sum(row.daily_seconds for row in active.values()) == 3600
            assert sum(row.weekly_seconds for row in active.values()) == 3600
            assert entry.options["bonus_date"] == "2026-11-21"
            assert entry.options["weekend_bonus"] == 0
        with patch.object(c, "async_refresh", side_effect=verified_refresh), \
             patch("custom_components.hal_gaming_control.smart_parent_control.dt_util.now",
                   return_value=now.replace(day=22)):
            await hass.services.async_call("button", "press",
                                           {"entity_id": bonus}, blocking=True)
            await hass.async_block_till_done()
            active = parent_smart_grants(entry.options, "pc1", now.replace(day=22))
            assert sum(row.daily_seconds for row in active.values()) == 1800
            assert sum(row.weekly_seconds for row in active.values()) == 3600
        assert entry.runtime_data is c
        assert not publish.called
    assert await hass.config_entries.async_unload(entry.entry_id)

@pytest.mark.parametrize("direct", [False, True])
async def test_agent_version_is_independent_of_update_capability_and_pc_availability(
        hass, enable_custom_integrations, mqtt_mock, direct):
    import json
    entry = MockConfigEntry(domain=DOMAIN, title=DATA["name"], unique_id="pc1", data=DATA)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    eid = registry.async_get_entity_id("sensor", DOMAIN, "pc1_agent_version")
    assert eid
    assert registry.async_get(eid).entity_category.value == "diagnostic"
    assert hass.states.get(eid).state == "unknown"

    def report(version, topic=ROOT+"/discovery", **extra):
        async_fire_mqtt_message(hass, topic, json.dumps(DATA | {
            "agent_version":version, "remote_update":False} | extra))

    report("0.1.1")
    await hass.async_block_till_done()
    assert hass.states.get(eid).state == "0.1.1"
    assert hass.states.get(eid).attributes["version_source"] == "last_reported"
    async_fire_mqtt_message(hass, ROOT+"/availability", "offline")
    await hass.async_block_till_done()
    assert hass.states.get(eid).state == "0.1.1"
    report("0.9.0", topic="SmartHouse/Gaming/pc2/discovery", device_id="pc2")
    await hass.async_block_till_done()
    assert hass.states.get(eid).state == "0.1.1"
    report("invalid")
    await hass.async_block_till_done()
    assert hass.states.get(eid).state == "unknown"
    report("0.2.0")
    await hass.async_block_till_done()
    assert hass.states.get(eid).state == "0.2.0"
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("direct", [True, False])
async def test_ha_owned_active_game_entity_is_present_in_both_modes(
        hass, enable_custom_integrations, mqtt_mock, direct):
    entry = MockConfigEntry(domain=DOMAIN, title=DATA["name"],
                            unique_id="pc1", data=DATA)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    assert registry.async_get_entity_id("sensor", DOMAIN, "pc1_active_game")
    for period in ("daily", "weekly"):
        assert registry.async_get_entity_id(
            "sensor", DOMAIN, "pc1_gaming_time_" + period)
    # No process-presence or agent-derived activity entities in either mode.
    for domain, key in (("sensor", "current_game"),
                        ("binary_sensor", "in_game"),
                        ("binary_sensor", "gaming_active")):
        assert registry.async_get_entity_id(domain, DOMAIN, "pc1_" + key) is None
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_ha_owned_active_game_uses_only_v3_not_legacy_scalar_topics(
        hass, enable_custom_integrations, mqtt_mock):
    options = {"tracked_apps": [{"process": "RobloxPlayerBeta.exe",
                                 "signature": None, "name": "Roblox"}]}
    entry = MockConfigEntry(domain=DOMAIN, title=DATA["name"], unique_id="pc1",
                            data=DATA, options=options)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    game = registry.async_get_entity_id("sensor", DOMAIN, "pc1_active_game")
    assert game is not None
    assert registry.async_get_entity_id("sensor", DOMAIN, "pc1_current_game") is None

    async def emit(*messages):
        for suffix, payload in messages:
            async_fire_mqtt_message(hass, ROOT + "/" + suffix, payload)
        await hass.async_block_till_done()

    with patch.object(mqtt, "async_publish", new_callable=AsyncMock) as publish:
        await emit(("availability", "online"), ("discovery", discovery_v3()),
                   ("state/current_game", "Roblox"),
                   ("state/active_game", "Roblox"),
                   ("state/gaming_active", "ON"))
        assert hass.states.get(game).state == "unavailable"
        assert entry.runtime_data.foreground._online is True
        assert entry.runtime_data.foreground.v3_capable is True
        await emit(("state/telemetry", v3()))
        assert entry.runtime_data.foreground.telemetry_order.received is not None
        assert hass.states.get(game).state == "Roblox"
        await emit(("state/active_game", "Spoofed Windows label"),
                   ("state/uptime", "9000"))
        assert hass.states.get(game).state == "Roblox"
        await emit(("state/telemetry", v3(seq=2, process="chrome.exe")))
        assert hass.states.get(game).state == "idle"
        await emit(("state/telemetry", v3(seq=3, state="unknown")))
        assert hass.states.get(game).state == "unavailable"
        await emit(("state/telemetry", "{malformed"))
        assert hass.states.get(game).state == "unavailable"
        publish.assert_not_awaited()
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_v3_foreground_is_device_scoped_and_resets_on_disconnect(
        hass, enable_custom_integrations, mqtt_mock):
    entries = [
        MockConfigEntry(domain=DOMAIN, title="PC " + pc, unique_id=pc,
                        data={**DATA, "device_id": pc, "name": "PC " + pc},
                        options={"tracked_apps": [{
                            "process": "RobloxPlayerBeta.exe",
                            "signature": None, "name": "Roblox"}]}
                        if pc == "pc1" else {"tracked_apps": []})
        for pc in ("pc1", "pc2")]
    for entry in entries:
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    ids = {pc: registry.async_get_entity_id(
        "sensor", DOMAIN, pc + "_active_game") for pc in ("pc1", "pc2")}
    assert all(ids.values())

    async def emit(pc, suffix, payload):
        async_fire_mqtt_message(
            hass, f"SmartHouse/Gaming/{pc}/{suffix}", payload)
        await hass.async_block_till_done()

    for pc in ("pc1", "pc2"):
        await emit(pc, "availability", "online")
        await emit(pc, "discovery", discovery_v3(pc, name="PC " + pc))
        await emit(pc, "state/telemetry", v3(pc))
    assert entries[0].runtime_data.foreground._online is True
    assert entries[0].runtime_data.foreground.v3_capable is True
    assert entries[0].runtime_data.foreground.telemetry_order.received is not None
    assert hass.states.get(ids["pc1"]).state == "Roblox"
    assert hass.states.get(ids["pc2"]).state == "idle"
    await emit("pc1", "availability", "offline")
    assert hass.states.get(ids["pc1"]).state == "unavailable"
    assert hass.states.get(ids["pc2"]).state == "idle"
    await emit("pc1", "availability", "online")
    assert hass.states.get(ids["pc1"]).state == "unavailable"
    await emit("pc1", "discovery", discovery_v3("pc1", name="PC pc1"))
    await emit("pc1", "state/telemetry",
               v3("pc1", seq=1, process="chrome.exe", epoch="c" * 32))
    assert hass.states.get(ids["pc1"]).state == "idle"
    for entry in entries:
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_live_ha_duration_display_is_exact_hms_and_numeric_history_remains(
        hass, enable_custom_integrations, mqtt_mock):
    entry = MockConfigEntry(domain=DOMAIN, title=DATA["name"], unique_id="pc1", data=DATA)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    pretty = registry.async_get_entity_id("sensor", DOMAIN, "pc1_gaming_time_display_daily")
    numeric = registry.async_get_entity_id("sensor", DOMAIN, "pc1_gaming_time_daily")
    weekly_pretty = registry.async_get_entity_id("sensor", DOMAIN, "pc1_gaming_time_display_weekly")
    assert all((pretty, numeric, weekly_pretty))
    entry.runtime_data.async_set_updated_data({
        "ready": True, "online": False, "active_game": "idle",
        "recorded_totals": {"daily": 711 * 60 + 3, "weekly": 12 * 3600 + 9},
        "totals": {"daily": 711 * 60 + 3, "weekly": 12 * 3600 + 9},
    })
    await hass.async_block_till_done()
    assert hass.states.get(pretty).state == "11h 51m 3s"
    assert hass.states.get(weekly_pretty).state == "12h 0m 9s"
    assert hass.states.get(pretty).attributes.get("device_class") is None
    assert hass.states.get(pretty).attributes.get("unit_of_measurement") is None
    assert float(hass.states.get(numeric).state) == 711
    assert hass.states.get(numeric).attributes["unit_of_measurement"] == "min"
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("direct", [False, True])
async def test_passive_restriction_sensor_runs_in_both_mqtt_modes_and_survives_reload(
        hass, enable_custom_integrations, mqtt_mock, direct):
    entry = MockConfigEntry(
        domain=DOMAIN, title=DATA["name"], unique_id="pc1", data=DATA,
        options={"enabled": True, "daily": 60, "weekly": 4200,
                 "actions": ["terminate_game", "lock_pc"]})
    entry.add_to_hass(hass)

    async def boot():
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    await boot()
    registry = er.async_get(hass)
    restriction = registry.async_get_entity_id(
        "binary_sensor", DOMAIN, "pc1_gaming_restriction")
    active_id = registry.async_get_entity_id("sensor", DOMAIN, "pc1_active_game")
    assert restriction and active_id
    assert registry.async_get_entity_id("binary_sensor", DOMAIN, "pc1_allowed") is None
    assert hass.states.get(restriction).state == "unavailable"

    c = entry.runtime_data
    def sample(ready=True, game="idle", seconds=3600):
        c.async_set_updated_data({
            "ready": ready, "online": ready, "active_game": game if ready else None,
            "active": [game] if ready and game != "idle" else [],
            "totals": {"daily": seconds, "weekly": seconds,
                       "per_game": {"Roblox": 0}} if ready else {},
            "recorded_totals": {"daily": seconds, "weekly": seconds},
        })

    with patch.object(mqtt, "async_publish", new_callable=AsyncMock) as publish:
        sample()
        await hass.async_block_till_done()
        assert hass.states.get(restriction).state == "on"
        assert hass.states.get(restriction).attributes["reasons"] == ["daily"]
        # An already-active restriction is still ON as a new game starts;
        # the independent Active game state transition is a second automation trigger.
        sample(game="Roblox")
        await hass.async_block_till_done()
        assert hass.states.get(restriction).state == "on"
        assert hass.states.get(active_id).state == "Roblox"
        sample(ready=False)
        await hass.async_block_till_done()
        assert hass.states.get(restriction).state == "unavailable"
        publish.assert_not_awaited()

    assert await hass.config_entries.async_unload(entry.entry_id)
    await boot()
    assert er.async_get(hass).async_get_entity_id(
        "binary_sensor", DOMAIN, "pc1_gaming_restriction") == restriction
    assert await hass.config_entries.async_unload(entry.entry_id)



@pytest.mark.parametrize("direct", [True, False])
async def test_rules_opt_in_switch_only_controls_passive_signal(
        hass, enable_custom_integrations, mqtt_mock, direct):
    entry = MockConfigEntry(
        domain=DOMAIN, title=DATA["name"], unique_id="pc1", data=DATA,
        options={"enabled": False, "daily": 0, "weekly": 300,
                 "actions": ["terminate_game", "lock_pc"]})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    toggle = registry.async_get_entity_id("switch", DOMAIN, "pc1_gaming_rules_enabled")
    restricted = registry.async_get_entity_id(
        "binary_sensor", DOMAIN, "pc1_gaming_restriction")
    assert toggle and restricted
    assert hass.states.get(toggle).state == "off"
    c = entry.runtime_data

    def observed():
        c.async_set_updated_data({
            "ready": True, "online": True, "active_game": "idle", "active": [],
            "totals": {"daily": 0, "weekly": 0, "per_game": {}},
        })

    with patch.object(mqtt, "async_publish", new_callable=AsyncMock) as publish:
        observed()
        await hass.async_block_till_done()
        assert hass.states.get(restricted).state == "off"
        await hass.services.async_call(
            "switch", "turn_on", {"entity_id": toggle}, blocking=True)
        await hass.async_block_till_done()
        assert entry.runtime_data is c
        assert entry.options["enabled"] is True
        assert hass.states.get(toggle).state == "on"
        observed()
        await hass.async_block_till_done()
        assert hass.states.get(restricted).state == "on"
        await hass.services.async_call(
            "switch", "turn_off", {"entity_id": toggle}, blocking=True)
        await hass.async_block_till_done()
        assert entry.options["enabled"] is False
        observed()
        await hass.async_block_till_done()
        assert hass.states.get(restricted).state == "off"
        publish.assert_not_awaited()
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_direct_terminate_command_is_retired():
    from types import SimpleNamespace
    from custom_components.hal_gaming_control.direct_mqtt import DirectAction

    c = SimpleNamespace(device_id="pc1", entry=SimpleNamespace(data={"name": "PC 1"}))
    with pytest.raises(ValueError, match="Unsupported gaming action"):
        DirectAction(c, "terminate_game")
    with pytest.raises(ValueError, match="Unsupported gaming action"):
        DirectAction(c, "arbitrary_command")


async def test_retired_button_and_policy_cleanup_is_device_scoped(
        hass, enable_custom_integrations, mqtt_mock):
    from homeassistant.const import Platform
    from homeassistant.config_entries import ConfigEntryDisabler

    apps = [{"process": "RobloxPlayerBeta.exe", "signature": None, "name": "Roblox"}]
    entry = MockConfigEntry(domain=DOMAIN, title=DATA["name"], unique_id="pc1",
                            data=DATA, options={"daily": 90, "weekly": 300,
                                                "tracked_apps": apps,
                                                "actions": ["terminate_game"]})
    entry.add_to_hass(hass)
    # HA starts all enabled entries when the integration is first loaded.
    # Keep the other entry disabled to exercise a single-entry migration.
    other = MockConfigEntry(domain=DOMAIN, title="Other PC", unique_id="pc2",
                            data=DATA | {"device_id": "pc2"},
                            disabled_by=ConfigEntryDisabler.USER)
    other.add_to_hass(hass)
    registry = er.async_get(hass)
    retired = registry.async_get_or_create(Platform.BUTTON, DOMAIN, "pc1_terminate_game",
                                           config_entry=entry).entity_id
    unrelated = registry.async_get_or_create(Platform.BUTTON, DOMAIN, "pc2_terminate_game",
                                             config_entry=other).entity_id
    targeted = registry.async_get_or_create(Platform.BUTTON, DOMAIN, "pc1_terminate_tracked_game",
                                            config_entry=entry).entity_id
    budget = registry.async_get_or_create(Platform.SENSOR, DOMAIN, "pc1_gaming_budget_remaining",
                                          config_entry=entry).entity_id
    with patch.object(mqtt, "async_publish", new_callable=AsyncMock) as publish:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert registry.async_get(retired) is None
        assert registry.async_get(unrelated) is not None
        assert registry.async_get(targeted) is not None
        assert registry.async_get(budget) is not None
        assert entry.options == {"daily": 90, "weekly": 300, "tracked_apps": apps}
        assert entry.data["games"] == []
        assert entry.data["actions"] == ["lock_pc"]
        assert hass.services.has_service(DOMAIN, "terminate_game")
        # Neither a stale retained advertisement nor a manual button setup
        # may re-create the old entity or publish the fixed PRESS command.
        async_fire_mqtt_message(hass, ROOT + "/discovery", discovery_v3())
        await hass.async_block_till_done()
        assert registry.async_get_entity_id("button", DOMAIN, "pc1_terminate_game") is None
        assert not any(call.args[1].endswith("/command/terminate_game")
                       for call in publish.await_args_list)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_error_state_activity_context_is_unique_and_transition_only(
        hass, enable_custom_integrations, mqtt_mock):
    """A real entity state change must identify its own integration cause."""
    from datetime import timedelta
    from homeassistant.components.logbook.processor import EventProcessor
    from homeassistant.components.recorder import get_instance
    from homeassistant.core import callback
    from homeassistant.setup import async_setup_component
    from homeassistant.util import dt as dt_util

    assert await async_setup_component(hass, "logbook", {})

    entry = MockConfigEntry(domain=DOMAIN, title=DATA["name"], unique_id="pc1", data=DATA)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    eid = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, "pc1_error_state")
    events = []

    @callback
    def collect(event):
        events.append(event)

    unsub = hass.bus.async_listen("hal_gaming_control_diagnostic_transition", collect)
    c = entry.runtime_data

    def write(state, reason, detail):
        c.async_set_updated_data(c.data | {"error_state": {
            "state": state, "attributes": {
                "reason_code": reason, "reason_description": detail,
                "active_error_count": 0,
            }}})

    write("OK", "HEALTHY", "Verified gameplay and Windows diagnostics are current.")
    await hass.async_block_till_done()
    events.clear()
    write("Waiting for telemetry", "POST_SCREEN_ON", "Verified display ON; waiting for a newer foreground observation.")
    await hass.async_block_till_done()
    state = hass.states.get(eid)
    assert state.state == "Waiting for telemetry"
    event, = events
    assert event.data["entity_id"] == eid
    assert event.data["reason_code"] == "POST_SCREEN_ON"
    assert event.data["previous_state"] == "OK"
    assert event.data["description"] == "Verified display ON; waiting for a newer foreground observation."
    assert state.context.id == event.context.id
    first_context = event.context.id
    write("Waiting for telemetry", "POST_SCREEN_ON", "Verified display ON; waiting for a newer foreground observation.")
    await hass.async_block_till_done()
    assert len(events) == 1
    write("Waiting for telemetry", "FOREGROUND_UNKNOWN", "Foreground observation is unknown.")
    await hass.async_block_till_done()
    assert len(events) == 2
    assert events[1].context.id != first_context
    write("OK", "HEALTHY", "Verified gameplay and Windows diagnostics are current.")
    await hass.async_block_till_done()
    assert len(events) == 3
    assert hass.states.get(eid).context.id == events[2].context.id
    assert events[2].context.id not in {events[0].context.id, events[1].context.id}
    await hass.async_block_till_done()
    recorder = get_instance(hass)
    await recorder.async_block_till_done()
    event_type = "hal_gaming_control_diagnostic_transition"
    assert event_type in hass.data["logbook"].external_events
    processor = EventProcessor(hass, (event_type,), entity_ids=[eid])
    now = dt_util.utcnow()
    rows = await recorder.async_add_executor_job(
        processor.get_events, now - timedelta(minutes=5), now + timedelta(minutes=5))
    wait = next(row for row in rows if row.get("state") == "Waiting for telemetry")
    assert wait["context_event_type"] == event_type
    assert wait["context_domain"] == DOMAIN
    assert "waiting for a newer foreground observation" in wait["context_name"]
    assert wait["context_message"] == events[0].data["message"]
    assert any(row.get("message") == events[1].data["message"] for row in rows)
    unsub()
    assert await hass.config_entries.async_unload(entry.entry_id)
