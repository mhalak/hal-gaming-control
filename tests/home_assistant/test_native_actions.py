"""Real HA native service actions (own domain, no button.press delegation)."""
import json
from pathlib import Path
from time import time
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.components import mqtt
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry, async_fire_mqtt_message,
)

from custom_components.hal_gaming_control.const import DOMAIN
from custom_components.hal_gaming_control.parent_bonus import parent_bonus_total

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("recorder_mock")]


@pytest.fixture
def expected_lingering_timers():
    return True


CONTRACT = (Path(__file__).resolve().parents[1] / "contracts" / "v3"
            / "telemetry-foreground.json")


def packet(device_id, seq, *, process="RobloxPlayerBeta.exe", state="foreground"):
    raw = json.loads(CONTRACT.read_text(encoding="utf-8"))
    raw.update(device_id=device_id, sequence=seq, observed_at=time(), epoch="a" * 32)
    raw["foreground"].update(
        state=state, process=process if state == "foreground" else None,
        signature=None, sample_age_ms=0)
    raw["display"].update(
        state="unknown", event_epoch=None, event_sequence=None,
        event_age_ms=None, sample_age_ms=None)
    return raw


def send(hass, device, suffix, data):
    async_fire_mqtt_message(
        hass, f"SmartHouse/Gaming/{device}/{suffix}",
        json.dumps(data) if isinstance(data, dict) else data)


def discovery(device, *, ui=False):
    return {"protocol_version": 1, "device_id": device, "name": device,
            "games": [], "actions": ["lock_pc"],
            "unified_telemetry_protocol": 3,
            **({"popup_ui_protocol": 1} if ui else {})}


async def setup_device(hass, device="pc1", *, direct=False, options=None):
    data = {"device_id": device, "name": device,
            "protocol_version": 1, "games": [], "actions": ["lock_pc"]}
    entry = MockConfigEntry(
        domain=DOMAIN, title=device, unique_id=device, data=data,
        options=options if options is not None else {
            "daily": 180, "weekly": 300,
            "tracked_apps": [{"name": "Roblox",
                              "process": "RobloxPlayerBeta.exe",
                              "signature": None}]})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    entity_id = er.async_get(hass).async_get_entity_id(
        "button", DOMAIN, device + "_terminate_tracked_game")
    assert entity_id is not None
    ha_device_id = er.async_get(hass).async_get(entity_id).device_id
    assert dr.async_get(hass).async_get(ha_device_id) is not None
    return entry, ha_device_id


async def make_fresh(hass, device="pc1", *, ui=False):
    send(hass, device, "discovery", discovery(device, ui=ui))
    send(hass, device, "availability", "online")
    send(hass, device, "state/telemetry", packet(device, 1))
    await hass.async_block_till_done()
    send(hass, device, "state/telemetry", packet(device, 2))
    await hass.async_block_till_done()


async def call(hass, name, device_id, **data):
    await hass.services.async_call(
        DOMAIN, name, {"device_id": device_id, **data}, blocking=True)


@pytest.mark.parametrize("direct", [False, True])
async def test_custom_actions_registered_in_ha_and_reject_stale_lock(
        hass, enable_custom_integrations, mqtt_mock, direct):
    entry, device_id = await setup_device(hass, direct=direct)
    for name in ("lock_pc", "terminate_game", "add_bonus", "set_unlimited", "popup"):
        assert hass.services.has_service(DOMAIN, name)

    with patch.object(mqtt, "async_publish", new_callable=AsyncMock) as publish:
        with pytest.raises(HomeAssistantError):
            await call(hass, "lock_pc", device_id)
        publish.assert_not_called()
        await make_fresh(hass)
        assert entry.runtime_data.foreground.current() == "Roblox"
        await call(hass, "lock_pc", device_id)
        publish.assert_awaited_once_with(
            hass, "SmartHouse/Gaming/pc1/command/lock_pc",
            "PRESS", qos=0, retain=False)
        send(hass, "pc1", "availability", "offline")
        await hass.async_block_till_done()
        with pytest.raises(HomeAssistantError):
            await call(hass, "lock_pc", device_id)
        assert publish.await_count == 1
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("direct", [False, True])
async def test_native_terminate_shares_single_use_capability_with_button(
        hass, enable_custom_integrations, mqtt_mock, direct):
    entry, device_id = await setup_device(hass, direct=direct)
    await make_fresh(hass)
    source = entry.runtime_data.foreground
    assert source.last_raw is not None
    raw = source.last_raw
    offer = {key: raw[key] for key in (
        "device_id", "epoch", "sequence", "observed_at", "process", "signature")}
    offer.update(version=1, token="b" * 32)
    send(hass, "pc1", "state/terminate_offer", offer)
    await hass.async_block_till_done()
    assert entry.runtime_data.termination.available

    with patch.object(mqtt, "async_publish", new_callable=AsyncMock) as publish:
        await call(hass, "terminate_game", device_id)
        assert publish.await_count == 1
        assert publish.call_args.args[:2] == (
            hass, "SmartHouse/Gaming/pc1/command/terminate_target")
        sent = json.loads(publish.call_args.args[2])
        assert sent["token"] == "b" * 32
        assert sent["device_id"] == "pc1"
        assert not entry.runtime_data.termination.available
        with pytest.raises(HomeAssistantError):
            await call(hass, "terminate_game", device_id)
        assert publish.await_count == 1

    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_smart_parent_actions_require_verified_budget_but_never_publish_commands(
        hass, enable_custom_integrations, mqtt_mock):
    entry, device_id = await setup_device(hass, options={
        "enabled": True, "daily": 180, "weekly": 4200, "unlimited": False})
    with patch.object(mqtt, "async_publish", new_callable=AsyncMock) as publish:
        with pytest.raises(HomeAssistantError):
            await call(hass, "add_bonus", device_id, minutes=15)
        assert "parent_bonus_journal" not in entry.options
        await make_fresh(hass)
        await call(hass, "add_bonus", device_id, minutes=15)
        await hass.async_block_till_done()
        from custom_components.hal_gaming_control.parent_bonus import parent_smart_grants
        stamp = __import__("homeassistant.util.dt", fromlist=["now"]).now()
        assert sum(row.daily_seconds for row in parent_smart_grants(entry.options, "pc1", stamp).values()) == 900
        assert entry.options["weekly"] == 4200
        await call(hass, "set_unlimited", device_id, enabled=True)
        await hass.async_block_till_done()
        assert entry.options["unlimited"] is True
        await call(hass, "set_unlimited", device_id, enabled=False)
        assert entry.options["unlimited"] is False
        publish.assert_not_called()
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("hide_fields", [
    {},
    {"heading": "Old heading", "description": "Old detail",
     "remaining_seconds": 45, "progress_percent": 8,
     "buttons": [{"id": "ok", "text": "OK", "color": "neutral"}]},
    {"heading": "", "description": "", "remaining_seconds": -1,
     "progress_percent": 101, "buttons": "invalid stale form value"},
    {"buttons": [{"id": "ok", "text": "OK", "color": "neutral"}] * 2},
])
async def test_popup_action_requires_advertised_agent_and_sends_fixed_ui_contract(
        hass, enable_custom_integrations, mqtt_mock, hide_fields):
    entry, device_id = await setup_device(hass)
    await make_fresh(hass, ui=False)
    buttons = [
        {"id": "ok", "text": "OK", "color": "neutral"},
        {"id": "more", "text": "Request more time", "color": "primary"},
    ]
    with patch.object(mqtt, "async_publish", new_callable=AsyncMock) as publish:
        with pytest.raises(HomeAssistantError, match="popup UI protocol"):
            await call(hass, "popup", device_id, heading="Gaming time remaining",
                       description="Weekly budget", remaining_seconds=598,
                       progress_percent=24, buttons=buttons)
        publish.assert_not_called()
        send(hass, "pc1", "discovery", discovery("pc1", ui=True))
        await hass.async_block_till_done()
        await call(hass, "popup", device_id, heading="Gaming time remaining",
                   description="Weekly budget", remaining_seconds=598,
                   progress_percent=24, buttons=buttons)
        assert publish.await_count == 1
        args = publish.call_args
        assert args.args[:2] == (hass, "SmartHouse/Gaming/pc1/ui/popup")
        assert args.kwargs == {"qos": 1, "retain": False}
        first = json.loads(args.args[2])
        assert first["version"] == 1 and first["operation"] == "upsert"
        assert first["view"]["remaining_seconds"] == 598
        assert first["display_stale_after_seconds"] > 598  # local tick reaches zero
        assert first["view"]["buttons"] == buttons
        await call(hass, "popup", device_id, heading="Another update",
                   remaining_seconds=45, progress_percent=8, buttons=[])
        second = json.loads(publish.call_args.args[2])
        assert second["popup_id"] == first["popup_id"]
        assert second["sequence"] > first["sequence"]
        await call(hass, "popup", device_id, operation="hide", **hide_fields)
        assert publish.await_count == 3
        hidden = json.loads(publish.call_args.args[2])
        assert hidden["operation"] == "hide" and "view" not in hidden
        assert hidden["popup_id"] == first["popup_id"]
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_actions_are_device_scoped_and_no_cross_pc_broadcast(
        hass, enable_custom_integrations, mqtt_mock):
    a, one = await setup_device(hass, "pc1")
    b, two = await setup_device(hass, "pc2")
    await make_fresh(hass, "pc1")
    with patch.object(mqtt, "async_publish", new_callable=AsyncMock) as publish:
        await call(hass, "lock_pc", one)
        assert publish.call_args.args[1] == "SmartHouse/Gaming/pc1/command/lock_pc"
        with pytest.raises(HomeAssistantError):
            await call(hass, "lock_pc", two)
        assert publish.await_count == 1
    assert await hass.config_entries.async_unload(a.entry_id)
    assert await hass.config_entries.async_unload(b.entry_id)



async def test_popup_response_ids_are_scoped_deduplicated_and_non_authoritative(
        hass, enable_custom_integrations, mqtt_mock):
    """Child UI clicks are events, not automatic bonus or OS commands."""
    from types import SimpleNamespace
    from unittest.mock import Mock

    entry, device_id = await setup_device(hass)
    await make_fresh(hass, ui=True)
    events = []
    unsub = hass.bus.async_listen(
        "hal_gaming_control_popup_response", lambda event: events.append(event.data))
    before_options = dict(entry.options)
    with patch.object(mqtt, "async_publish", new_callable=AsyncMock) as publish:
        await call(hass, "popup", device_id,
                   heading="Gaming time remaining", description="Weekly budget",
                   remaining_seconds=598, progress_percent=24,
                   buttons=[{"id": "request_more", "text": "More time", "color": "primary"}])
        outgoing = json.loads(publish.call_args.args[2])
        response = {
            "version": 1, "device_id": "pc1", "popup_id": outgoing["popup_id"],
            "event_id": "c" * 32, "kind": "button", "button_id": "request_more",
        }
        def receive(value, retain=False):
            entry.runtime_data.popup._on_popup_event(SimpleNamespace(
                topic="SmartHouse/Gaming/pc1/ui/popup_event",
                payload=json.dumps(value), retain=retain))
        receive(response, retain=True)
        receive(response | {"device_id": "pc2"})
        receive(response | {"button_id": "not_approved"})
        receive(response | {"popup_id": "e" * 32})
        receive(response)
        receive(response)  # MQTT QoS 1 duplicate
        await hass.async_block_till_done()
        assert len(events) == 1
        assert events[0]["button_id"] == "request_more"
        assert events[0]["device_id"] == "pc1"
        assert entry.options == before_options  # no Parent bonus granted
        assert publish.await_count == 1

        # Closing is distinct from a button event and has no button_id.
        receive({k: v for k, v in (response | {
            "kind": "closed", "event_id": "d" * 32}).items() if k != "button_id"})
        await hass.async_block_till_done()
        assert len(events) == 2
        assert events[-1]["kind"] == "closed"
        assert "button_id" not in events[-1]
    unsub()
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_smart_threshold_trigger_crosses_once_and_rearms(hass):
    from types import SimpleNamespace
    from unittest.mock import Mock
    from homeassistant.helpers.trigger import TriggerConfig
    from custom_components.hal_gaming_control.trigger import RemainingBudgetTrigger

    config = await RemainingBudgetTrigger.async_validate_config(hass, {
        "options": {"minutes": 10, "device_id": ["device-a", "device-b"]}})
    trigger = RemainingBudgetTrigger(hass, TriggerConfig(
        key=DOMAIN + ".remaining_budget_reached", options=config["options"]))
    registry = Mock()
    registry.async_get.side_effect = lambda entity_id: {
        "sensor.a": SimpleNamespace(platform=DOMAIN, unique_id="a_gaming_budget_remaining", device_id="device-a"),
        "sensor.b": SimpleNamespace(platform=DOMAIN, unique_id="b_gaming_budget_remaining", device_id="device-b"),
        "sensor.c": SimpleNamespace(platform=DOMAIN, unique_id="c_gaming_budget_remaining", device_id="device-c"),
        "sensor.foreign": SimpleNamespace(platform="other", unique_id="a_gaming_budget_remaining", device_id="device-a"),
    }.get(entity_id)
    action = Mock()
    def put(entity, seconds, status="limited"):
        hass.states.async_set(entity, seconds / 60 if seconds is not None else "unknown",
                              {"remaining_seconds": seconds, "budget_status": status})
    with patch("custom_components.hal_gaming_control.trigger.er.async_get", return_value=registry):
        detach = await trigger.async_attach_runner(action)
        put("sensor.a", 599)  # startup inside range: no warning
        put("sensor.a", 580)
        put("sensor.a", 700)
        put("sensor.a", 600)
        put("sensor.a", 590)
        put("sensor.b", 700)
        put("sensor.b", 550)
        put("sensor.c", 700)
        put("sensor.c", 590)
        put("sensor.foreign", 700)
        put("sensor.foreign", 590)
        put("sensor.a", None, "unknown")
        put("sensor.a", 500)  # reconnect: no warning
        put("sensor.a", 800)
        put("sensor.a", 0)  # obsolete positive warning suppressed
        put("sensor.a", 1000)
        put("sensor.a", 400)
        await hass.async_block_till_done()
        assert [call.args[0]["device_id"] for call in action.call_args_list] == [
            "device-a", "device-b", "device-a"]
        assert [call.args[0]["remaining_seconds"] for call in action.call_args_list] == [600, 550, 400]
        detach()
        put("sensor.a", 700)
        put("sensor.a", 600)
        await hass.async_block_till_done()
        assert action.call_count == 3


async def test_smart_threshold_zero_any_device_and_validation(hass):
    from types import SimpleNamespace
    from unittest.mock import Mock
    import probatio
    from homeassistant.helpers.trigger import TriggerConfig
    from custom_components.hal_gaming_control.trigger import RemainingBudgetTrigger
    for value in (-1, True, 1.5, 10081):
        with pytest.raises(probatio.Invalid):
            await RemainingBudgetTrigger.async_validate_config(hass, {"options": {"minutes": value}})
    config = await RemainingBudgetTrigger.async_validate_config(hass, {"options": {"minutes": 0}})
    trigger = RemainingBudgetTrigger(hass, TriggerConfig(key=DOMAIN + ".remaining_budget_reached",
                                                         options=config["options"]))
    registry = Mock()
    registry.async_get.return_value = SimpleNamespace(
        platform=DOMAIN, unique_id="pc_gaming_budget_remaining", device_id="pc")
    action = Mock()
    with patch("custom_components.hal_gaming_control.trigger.er.async_get", return_value=registry):
        detach = await trigger.async_attach_runner(action)
        hass.states.async_set("sensor.pc", 1, {"remaining_seconds": 60, "budget_status": "limited"})
        hass.states.async_set("sensor.pc", 0, {"remaining_seconds": 0, "budget_status": "limited"})
        hass.states.async_set("sensor.pc", 0, {"remaining_seconds": 0, "budget_status": "limited", "extra": True})
        await hass.async_block_till_done()
        assert action.call_count == 1
        assert action.call_args.args[0]["device_id"] == "pc"
        detach()


async def test_popup_automatic_fields_use_effective_budget_independently(
        hass, enable_custom_integrations, mqtt_mock):
    entry, device_id = await setup_device(hass, options={
        "enabled": True, "daily": 60, "weekly": 300, "schedule_enabled": False})
    await make_fresh(hass, ui=True)
    c = entry.runtime_data
    with patch.object(c, "async_refresh", new_callable=AsyncMock), \
         patch.object(mqtt, "async_publish", new_callable=AsyncMock) as publish:
        c.data = {"ready": True, "totals": {"daily": 3000, "weekly": 3000}}
        await call(hass, "popup", device_id, heading="Warning",
                   countdown_mode="automatic", progress_mode="automatic",
                   description_mode="automatic")
        view = json.loads(publish.call_args.args[2])["view"]
        assert view["remaining_seconds"] == 600
        assert view["progress_percent"] == pytest.approx(100 / 6)
        assert view["description"] == "Daily budget"
        await call(hass, "popup", device_id, heading="Warning",
                   countdown_mode="automatic", progress_percent=42)
        view = json.loads(publish.call_args.args[2])["view"]
        assert view["remaining_seconds"] == 600
        assert view["progress_percent"] == 42
        await call(hass, "popup", device_id, heading="Warning",
                   remaining_seconds=50, progress_mode="automatic")
        view = json.loads(publish.call_args.args[2])["view"]
        assert view["remaining_seconds"] == 50
        assert view["progress_percent"] == pytest.approx(100 / 6)
        c.data = {"ready": False, "totals": {}}
        count = publish.await_count
        with pytest.raises(HomeAssistantError, match="finite effective budget"):
            await call(hass, "popup", device_id, heading="Warning",
                       countdown_mode="automatic", progress_mode="automatic")
        assert publish.await_count == count
        await call(hass, "popup", device_id, operation="hide",
                   countdown_mode="stale", progress_mode="stale")
        assert json.loads(publish.call_args.args[2])["operation"] == "hide"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_v2_popup_shared_wire_refresh_and_dismissal(hass, enable_custom_integrations, mqtt_mock):
    from types import SimpleNamespace
    from time import time
    entry, device_id = await setup_device(hass, options={
        "enabled": True, "daily": 60, "weekly": 300, "schedule_enabled": False})
    await make_fresh(hass, ui=True)
    send(hass, "pc1", "discovery", discovery("pc1", ui=True) | {"popup_ui_protocols": [1, 2]})
    await hass.async_block_till_done()
    c = entry.runtime_data
    fixtures = Path(__file__).resolve().parents[1] / "contracts" / "v2"
    def assert_wire(packet, name):
        expected = json.loads((fixtures / ("popup-" + name + ".json")).read_text())
        assert abs(packet["issued_at"] - time()) < 10
        assert len(packet["producer_epoch"]) == len(packet["popup_id"]) == 32
        assert packet | {"issued_at": expected["issued_at"],
                         "producer_epoch": expected["producer_epoch"],
                         "popup_id": expected["popup_id"]} == expected
    with patch.object(c, "async_refresh", new_callable=AsyncMock), \
         patch.object(mqtt, "async_publish", new_callable=AsyncMock) as publish:
        c.data = {"ready": True, "active_game": "Roblox",
                  "totals": {"daily": 1800, "weekly": 1800}}
        await call(hass, "popup", device_id, heading="Gaming time remaining",
                   countdown_mode="hidden", progress_mode="automatic",
                   description_mode="automatic")
        initial = json.loads(publish.call_args.args[2])
        assert_wire(initial, "upsert")
        c.data = {"ready": True, "active_game": "idle",
                  "totals": {"daily": 2160, "weekly": 2160}}
        await c.popup.async_sync()
        refresh = json.loads(publish.call_args.args[2])
        assert_wire(refresh, "refresh")
        assert refresh["popup_id"] == initial["popup_id"]
        c.popup._on_popup_event(SimpleNamespace(topic="SmartHouse/Gaming/pc1/ui/popup_event",
            retain=False, payload=json.dumps({"version": 1, "device_id": "pc1",
            "popup_id": initial["popup_id"], "event_id": "c"*32, "kind": "closed"})))
        before = publish.await_count
        await c.popup.async_sync()
        assert publish.await_count == before
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_hidden_popup_mode_requires_v2_and_ignores_stale_values(hass, enable_custom_integrations, mqtt_mock):
    entry, device_id = await setup_device(hass)
    await make_fresh(hass, ui=True)
    with patch.object(mqtt, "async_publish", new_callable=AsyncMock) as publish:
        with pytest.raises(HomeAssistantError, match="v2"):
            await call(hass, "popup", device_id, heading="Notice",
                       countdown_mode="hidden", progress_mode="hidden")
        publish.assert_not_called()
        send(hass, "pc1", "discovery", discovery("pc1", ui=True) | {"popup_ui_protocols": [1, 2]})
        await hass.async_block_till_done()
        await call(hass, "popup", device_id, heading="Notice", countdown_mode="hidden",
                   progress_mode="hidden", remaining_seconds=-5, progress_percent=101)
        packet = json.loads(publish.call_args.args[2])
        assert packet["version"] == 2
        assert packet["view"]["remaining_seconds"] is None
        assert packet["view"]["progress_percent"] is None
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_v2_live_popup_mixed_fields_bonus_pause_and_unknown(hass, enable_custom_integrations, mqtt_mock):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    entry, device_id = await setup_device(hass, options={
        "enabled": True, "daily": 60, "weekly": 300, "schedule_enabled": False})
    await make_fresh(hass, ui=True)
    send(hass, "pc1", "discovery", discovery("pc1", ui=True) | {"popup_ui_protocols": [1, 2]})
    await hass.async_block_till_done()
    c = entry.runtime_data
    stamp = datetime(2026, 11, 25, 21, 50, tzinfo=ZoneInfo("Europe/Zagreb"))
    with patch.object(c, "async_refresh", new_callable=AsyncMock), \
         patch.object(mqtt, "async_publish", new_callable=AsyncMock) as publish, \
         patch("custom_components.hal_gaming_control.popup_view.dt_util.now", return_value=stamp):
        c.data = {"ready": True, "active_game": "idle",
                  "totals": {"daily": 1800, "weekly": 1800}}
        await call(hass, "popup", device_id, heading="Warning",
                   countdown_mode="automatic", progress_percent=42)
        initial = json.loads(publish.call_args.args[2])
        assert initial["view"]["countdown_running"] is False
        assert initial["view"]["progress_seconds"] is None
        c.data["active_game"] = "Roblox"
        await c.popup.async_sync()
        patch_view = json.loads(publish.call_args.args[2])["view"]
        assert patch_view == {"remaining_seconds": 1800, "countdown_running": True}
        # A live setting update changes the limiting source. A schedule ticks
        # while idle, unlike a quota; manual progress is never reanchored.
        c.data["active_game"] = "idle"
        hass.config_entries.async_update_entry(entry, options=entry.options | {
            "schedule_enabled": True, "schedule_start": "16:00", "schedule_end": "22:00"})
        await c.popup.async_sync()
        assert json.loads(publish.call_args.args[2])["view"] == {
            "remaining_seconds": 600, "countdown_running": True}
        c.data = {"ready": False, "totals": {}}
        await c.popup.async_sync()
        assert json.loads(publish.call_args.args[2])["operation"] == "hide"
        count = publish.await_count
        c.data = {"ready": True, "active_game": "Roblox",
                  "totals": {"daily": 1800, "weekly": 1800}}
        await c.popup.async_sync()
        assert publish.await_count == count
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_mqtt_callbacks_run_on_ha_event_loop_and_only_notify_terminate(
        hass, enable_custom_integrations, mqtt_mock):
    """#263: use MQTT dispatch, not a direct invocation of the handler."""
    from homeassistant.core import is_callback

    entry, _ = await setup_device(hass)
    await make_fresh(hass)
    coordinator = entry.runtime_data
    target = coordinator.termination
    for handler in (target._on_offer, coordinator.popup._on_discovery,
                    coordinator.popup._on_popup_event):
        assert is_callback(handler)
    raw = coordinator.foreground.last_raw
    offer = {key: raw[key] for key in (
        "device_id", "epoch", "sequence", "observed_at", "process", "signature")}
    offer.update(version=1, token="b" * 32)
    eid = er.async_get(hass).async_get_entity_id(
        "button", DOMAIN, "pc1_terminate_tracked_game")
    with patch.object(coordinator, "async_update_listeners",
                      wraps=coordinator.async_update_listeners) as refresh:
        for _ in range(3):
            send(hass, "pc1", "state/terminate_offer", offer)
            await hass.async_block_till_done()
            assert hass.states.get(eid).state != "unavailable"
        send(hass, "pc1", "state/terminate_offer", {"invalid": True})
        await hass.async_block_till_done()
        assert hass.states.get(eid).state == "unavailable"
        refresh.assert_not_called()
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("reason", ["daily", "schedule"])
async def test_restriction_trigger_relaunch_late_offer_and_guard(
        hass, enable_custom_integrations, mqtt_mock, reason):
    """Use actual HA registry, coordinator, MQTT decoder and native service."""
    from unittest.mock import Mock
    from homeassistant.helpers.trigger import TriggerConfig
    from custom_components.hal_gaming_control.trigger import RestrictionViolatedTrigger

    options = {"enabled": True, "daily": 0, "weekly": 300,
               "tracked_apps": [{"name": "Roblox", "process": "RobloxPlayerBeta.exe",
                                 "signature": None}]}
    if reason == "schedule":
        from homeassistant.util import dt as dt_util
        from datetime import timedelta
        now = dt_util.now()
        start = (now + timedelta(hours=1)).strftime("%H:%M")
        end = (now + timedelta(hours=2)).strftime("%H:%M")
        options.update(daily=180, schedule_enabled=True, schedule_start=start,
                       schedule_end=end, weekend_schedule_start=start, weekend_schedule_end=end)
    entry, device_id = await setup_device(hass, options=options)
    c = entry.runtime_data
    config = await RestrictionViolatedTrigger.async_validate_config(hass, {})
    trigger = RestrictionViolatedTrigger(hass, TriggerConfig(
        key=DOMAIN + ".restriction_violated", options=config["options"]))
    action = Mock()
    with patch("custom_components.hal_gaming_control.trigger.async_track_time_interval") as timer:
        detach = await trigger.async_attach_runner(action)
        tick = timer.call_args.args[1]
        tick(None)  # No live evidence at attachment.
        action.assert_not_called()
        await make_fresh(hass)
        assert c.restriction_violation() == ("Roblox", [reason])
        tick(None)  # Foreground alone is not a valid termination offer.
        action.assert_not_called()

        async def offer(token):
            raw = c.foreground.last_raw
            payload = {key: raw[key] for key in (
                "device_id", "epoch", "sequence", "observed_at", "process", "signature")}
            send(hass, "pc1", "state/terminate_offer", payload | {"version": 1, "token": token})
            await hass.async_block_till_done()
            assert c.termination.available

        await offer("b" * 32)
        tick(None)
        tick(None)
        action.assert_called_once()
        assert action.call_args.args[0] == {
            "device_id": device_id, "active_game": "Roblox", "reasons": [reason],
            "reason": reason}
        with patch.object(mqtt, "async_publish", new_callable=AsyncMock) as publish:
            await call(hass, "terminate_game", device_id, require_restriction=True)
            assert publish.await_count == 1
            assert not c.termination.available

            send(hass, "pc1", "state/telemetry", packet("pc1", 3, state="idle"))
            await hass.async_block_till_done()
            tick(None)
            send(hass, "pc1", "state/telemetry", packet("pc1", 4))
            await hass.async_block_till_done()
            await offer("c" * 32)
            tick(None)
            assert action.call_count == 2
            # The parent changes policy after dispatch but before execution.
            await call(hass, "set_unlimited", device_id, enabled=True)
            await hass.async_block_till_done()
            await call(hass, "terminate_game", device_id, require_restriction=True)
            assert publish.await_count == 1
            tick(None)
            assert action.call_count == 2
            # Manual parent termination still works with Unlimited enabled.
            await call(hass, "terminate_game", device_id)
            assert publish.await_count == 2
        detach()
        timer.return_value.assert_called_once()
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_restriction_trigger_filters_devices_and_retries_fresh_offers(hass):
    """Exercise the actual trigger dispatch callback with controlled time."""
    from types import SimpleNamespace
    from unittest.mock import Mock
    from homeassistant.config_entries import ConfigEntryState
    from homeassistant.helpers.trigger import TriggerConfig
    from custom_components.hal_gaming_control.trigger import RestrictionViolatedTrigger

    def pc(name):
        return SimpleNamespace(device_id=name,
            restriction_violation=Mock(return_value=("Roblox", ["schedule"])),
            termination=SimpleNamespace(available=True, offer={"token": "first"}))

    a, b = pc("a"), pc("b")
    entries = [SimpleNamespace(state=ConfigEntryState.LOADED, runtime_data=c) for c in (a, b)]
    registry = Mock()
    registry.async_get_device.side_effect = lambda *, identifiers: SimpleNamespace(
        id="id-" + next(iter(identifiers))[1][-1])
    action = Mock()
    config = await RestrictionViolatedTrigger.async_validate_config(
        hass, {"options": {"device_id": ["id-a"]}})
    trigger = RestrictionViolatedTrigger(hass, TriggerConfig(
        key=DOMAIN + ".restriction_violated", options=config["options"]))
    with patch("custom_components.hal_gaming_control.trigger.dr.async_get", return_value=registry), \
         patch.object(hass.config_entries, "async_entries", return_value=entries), \
         patch("custom_components.hal_gaming_control.trigger.async_track_time_interval") as timer, \
         patch("custom_components.hal_gaming_control.trigger.monotonic", return_value=0) as clock:
        detach = await trigger.async_attach_runner(action)
        tick = timer.call_args.args[1]
        tick(None)
        assert action.call_count == 1
        assert action.call_args.args[0]["device_id"] == "id-a"
        b.restriction_violation.assert_not_called()
        a.termination.offer = {"token": "second"}
        clock.return_value = 4
        tick(None)
        assert action.call_count == 1
        clock.return_value = 5
        tick(None)
        assert action.call_count == 2
        tick(None)
        assert action.call_count == 2
        a.restriction_violation.return_value = (None, [])
        tick(None)
        a.restriction_violation.return_value = ("Minecraft", ["game:Minecraft"])
        a.termination.offer = {"token": "third"}
        tick(None)
        assert action.call_count == 3
        assert action.call_args.args[0]["reason"] == "game:Minecraft"
        detach()
        timer.return_value.assert_called_once()


async def test_native_gaming_penalties_are_local_reversible_and_guarded(
        hass, enable_custom_integrations, mqtt_mock):
    from custom_components.hal_gaming_control.gaming_penalty import active_penalties
    from homeassistant.util import dt as dt_util

    entry, device_id = await setup_device(hass, options={
        "enabled": True, "daily": 120, "weekly": 300,
        "tracked_apps": [{"name": "Roblox", "process": "RobloxPlayerBeta.exe",
                          "signature": None}]})
    c = entry.runtime_data
    with patch.object(mqtt, "async_publish", new_callable=AsyncMock) as publish:
        await make_fresh(hass)
        await call(hass, "add_penalty", device_id, minutes=30)
        await hass.async_block_till_done()
        assert active_penalties(entry.options, "pc1", dt_util.now())[0]["seconds"] == 1800
        assert entry.options["daily"] == 120
        await call(hass, "cancel_today", device_id)
        await hass.async_block_till_done()
        assert "penalty" in c.restriction_violation()[1]
        await call(hass, "cancel_today", device_id)
        await hass.async_block_till_done()
        assert len(active_penalties(entry.options, "pc1", dt_util.now())) == 2
        selector = er.async_get(hass).async_get_entity_id(
            "select", DOMAIN, "pc1_parent_bonus_undo_target")
        assert any("Gaming cancelled today" in label and "⛔" in label
                   for label in hass.states.get(selector).attributes["options"])
        await call(hass, "set_unlimited", device_id, enabled=True)
        await hass.async_block_till_done()
        assert c.restriction_violation() == (None, [])
        await call(hass, "set_unlimited", device_id, enabled=False)
        await hass.async_block_till_done()
        assert "penalty" in c.restriction_violation()[1]
        publish.assert_not_called()
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_persistent_suspension_native_action_and_mutual_exclusion(
        hass, enable_custom_integrations, mqtt_mock):
    from custom_components.hal_gaming_control.smart_policy import effective_snapshot
    from homeassistant.util import dt as dt_util

    entry, device_id = await setup_device(hass, options={
        "enabled": False, "unlimited": True, "daily": -1, "weekly": -1,
        "tracked_apps": [{"name": "Roblox", "process": "RobloxPlayerBeta.exe",
                          "signature": None}]})
    peer, peer_id = await setup_device(hass, device="pc2")
    with patch.object(mqtt, "async_publish", new_callable=AsyncMock) as publish:
        await call(hass, "set_suspended", device_id, enabled=True)  # offline
        await hass.async_block_till_done()
        assert entry.options["gaming_suspended"] is True
        assert entry.options["unlimited"] is False
        assert not peer.options.get("gaming_suspended", False)
        assert peer_id != device_id
        with pytest.raises(HomeAssistantError, match="suspension"):
            await call(hass, "set_unlimited", device_id, enabled=True)
        await make_fresh(hass)
        c = entry.runtime_data
        assert c.restriction_violation() == ("Roblox", ["suspended"])
        snapshot = effective_snapshot(c.options, c.data["totals"], dt_util.now(),
                                      c.device_id, ready=True)
        assert snapshot.selection.remaining_seconds == 0
        await call(hass, "set_suspended", device_id, enabled=False)
        await hass.async_block_till_done()
        assert c.restriction_violation() == (None, [])
        assert entry.options["unlimited"] is False
        assert entry.options["enabled"] is False
        publish.assert_not_called()
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert await hass.config_entries.async_unload(peer.entry_id)


async def test_unlimited_native_override_persists_and_suspension_closes_interval(
        hass, enable_custom_integrations, mqtt_mock):
    from custom_components.hal_gaming_control.unlimited_bonus import KEY, unlimited_credits
    from homeassistant.util import dt as dt_util
    from datetime import timedelta

    entry, device_id = await setup_device(hass, options={
        "enabled": True, "daily": 120, "weekly": 300,
        "tracked_apps": [{"name": "Roblox", "process": "RobloxPlayerBeta.exe",
                          "signature": None}]})
    await call(hass, "set_unlimited", device_id, enabled=True)
    await hass.async_block_till_done()
    saved = entry.options[KEY]
    start = saved["intervals"][0][0]
    assert saved["intervals"][0][1] is None
    await call(hass, "set_unlimited", device_id, enabled=True)
    assert entry.options[KEY] == saved
    # A restart/reload must retain the original open interval, not recreate it.
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.options[KEY] == saved
    await call(hass, "set_suspended", device_id, enabled=True)
    await hass.async_block_till_done()
    first, end = entry.options[KEY]["intervals"][0]
    assert first == start and end >= start
    assert entry.options["gaming_suspended"] is True
    assert entry.options["unlimited"] is False
    stamp = dt_util.now() + timedelta(seconds=10)
    assert unlimited_credits(entry.options, "pc1", stamp,
                             ((start, end + 5, "Roblox"),))["weekly"] <= end - start
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_native_sync_bonus_is_exact_idempotent_and_device_local(
        hass, enable_custom_integrations, mqtt_mock):
    from homeassistant.util import dt as dt_util
    from custom_components.hal_gaming_control.smart_policy import effective_snapshot
    from custom_components.hal_gaming_control.smart_bonus_transaction import prepare_sync_grant

    stamp = dt_util.now()
    # Peer has no bonus; the target has a bonus but still has less time left.
    policy = {"enabled": True, "daily": 15, "weekly": 300}
    target_opts = prepare_sync_grant(policy | {"daily": 2}, "pc1", stamp, 30,
                                     {"daily": 120, "weekly": 18000})
    peer_opts = policy
    target, target_id = await setup_device(hass, "pc1", options=target_opts)
    peer, peer_id = await setup_device(hass, "pc2", options=peer_opts)
    assert target_id != peer_id
    assert hass.services.has_service(DOMAIN, "sync_bonus")
    select_id = er.async_get(hass).async_get_entity_id("select", DOMAIN, "pc1_sync_bonus")
    assert select_id is not None
    assert er.async_get(hass).async_get_entity_id("button", DOMAIN, "pc1_sync_bonus") is None
    with patch.object(mqtt, "async_publish", new_callable=AsyncMock) as publish:
        with pytest.raises(HomeAssistantError):
            await call(hass, "sync_bonus", target_id, source_device_id=peer_id)
        assert target.options == target_opts
        await make_fresh(hass, "pc1")
        # No verified peer balance while offline: reject the explicit source.
        with pytest.raises(HomeAssistantError):
            await call(hass, "sync_bonus", target_id, source_device_id=peer_id)
        assert target.options == target_opts
        await make_fresh(hass, "pc2")
        await call(hass, "sync_bonus", target_id, source_device_id=peer_id)
        await hass.async_block_till_done()
        events = target.options["parent_bonus_journal"]["events"]
        assert len(events) == 2 and events[-1]["amount_seconds"] == 750
        assert events[-1]["source"] == "sync"
        assert events[-1]["sync_source_device_id"] == "pc2"
        snapshot = effective_snapshot(target.options, {"daily": 0, "weekly": 0},
                                      dt_util.now(), "pc1", ready=True)
        assert snapshot.selection.remaining_seconds == 900
        assert peer.options == peer_opts
        saved = dict(target.options)
        await call(hass, "sync_bonus", target_id, source_device_id=peer_id)
        assert target.options == saved
        publish.assert_not_called()
    assert await hass.config_entries.async_unload(target.entry_id)
    assert await hass.config_entries.async_unload(peer.entry_id)


async def test_native_sync_rejects_suspension_and_serializes_concurrent_topups(
        hass, enable_custom_integrations, mqtt_mock):
    import asyncio
    from homeassistant.util import dt as dt_util
    from custom_components.hal_gaming_control.parent_bonus import add_parent_grant
    from custom_components.hal_gaming_control.bonus_sync import bonus_entitlement_seconds

    stamp = dt_util.now()
    policy = {"enabled": True, "daily": 120, "weekly": 300}
    target, device_id = await setup_device(hass, "pc1", options=policy)
    peer, peer_id = await setup_device(hass, "pc2", options=add_parent_grant(policy, "pc2", stamp, 30))
    other, _ = await setup_device(hass, "pc3", options=add_parent_grant(policy, "pc3", stamp, 10))
    await make_fresh(hass, "pc1")
    await make_fresh(hass, "pc2")
    await make_fresh(hass, "pc3")
    await call(hass, "set_suspended", device_id, enabled=True)
    await hass.async_block_till_done()
    with pytest.raises(HomeAssistantError, match="suspended"):
        await call(hass, "sync_bonus", device_id, source_device_id=peer_id)
    assert "parent_bonus_journal" not in target.options
    await call(hass, "set_suspended", device_id, enabled=False)
    await hass.async_block_till_done()
    await asyncio.gather(call(hass, "sync_bonus", device_id, source_device_id=peer_id),
                         call(hass, "sync_bonus", device_id, source_device_id=peer_id))
    await hass.async_block_till_done()
    assert bonus_entitlement_seconds(target.options, "pc1", dt_util.now()) == 1800
    assert len(target.options["parent_bonus_journal"]["events"]) == 1
    assert bonus_entitlement_seconds(other.options, "pc3", dt_util.now()) == 600
    for entry in (target, peer, other):
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_native_sync_select_shows_equal_schedule_and_signed_peer_differences(
        hass, enable_custom_integrations, mqtt_mock):
    from datetime import timedelta
    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    now = dt_util.now()
    start = (now - timedelta(hours=1)).strftime("%H:%M")
    end = (now + timedelta(hours=1)).strftime("%H:%M")
    schedule = {"enabled": True, "daily": 180, "weekly": 300,
                "schedule_enabled": True, "schedule_start": start, "schedule_end": end,
                "weekend_schedule_start": start, "weekend_schedule_end": end}
    target, _ = await setup_device(hass, "pc1", options=schedule)
    equal, _ = await setup_device(hass, "pc2", options=schedule)
    lower, _ = await setup_device(hass, "pc3", options={
        "enabled": True, "daily": 15, "weekly": 300, "schedule_enabled": False})
    for device in ("pc1", "pc2", "pc3"):
        await make_fresh(hass, device)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=6))
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    target_select = registry.async_get_entity_id("select", DOMAIN, "pc1_sync_bonus")
    lower_select = registry.async_get_entity_id("select", DOMAIN, "pc3_sync_bonus")
    state = hass.states.get(target_select)
    assert state.state == "Select device"
    assert state.attributes["sync_status"] == "Ready"
    choices = state.attributes["options"]
    assert any(label.startswith("0 min – pc2 (") for label in choices)
    assert any(label.startswith("-") and "pc3 (" in label for label in choices)
    assert any(label.startswith("+") and "pc1 (" in label
               for label in hass.states.get(lower_select).attributes["options"])
    for entry in (target, equal, lower):
        assert "parent_bonus_journal" not in entry.options
        assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("reason", ["daily", "weekly", "schedule", "suspended"])
async def test_restriction_popup_after_matching_termination_result(
        hass, enable_custom_integrations, mqtt_mock, reason):
    """A popup is a consequence of confirmed termination, not a publish."""
    from datetime import timedelta
    from homeassistant.util import dt as dt_util

    options = {"enabled": True, "daily": 180, "weekly": 300,
               "tracked_apps": [{"name": "Roblox", "process": "RobloxPlayerBeta.exe",
                                 "signature": None}]}
    if reason in ("daily", "weekly"):
        options[reason] = 0
    elif reason == "suspended":
        options["gaming_suspended"] = True
    else:
        now = dt_util.now()
        start = (now + timedelta(hours=1)).strftime("%H:%M")
        end = (now + timedelta(hours=2)).strftime("%H:%M")
        options.update(schedule_enabled=True, schedule_start=start, schedule_end=end,
                       weekend_schedule_start=start, weekend_schedule_end=end)
    entry, device_id = await setup_device(hass, options=options)
    c = entry.runtime_data
    await make_fresh(hass, ui=True)
    send(hass, "pc1", "discovery",
         discovery("pc1", ui=True) | {"popup_ui_protocols": [1, 2],
                                      "terminate_exit_confirmation_protocol": 1})
    await hass.async_block_till_done()

    async def offer(token, seq):
        send(hass, "pc1", "state/telemetry", packet("pc1", seq))
        await hass.async_block_till_done()
        raw = c.foreground.last_raw
        payload = {key: raw[key] for key in (
            "device_id", "epoch", "sequence", "observed_at", "process", "signature")}
        send(hass, "pc1", "state/terminate_offer",
             payload | {"version": 1, "token": token})
        await hass.async_block_till_done()

    with patch.object(mqtt, "async_publish", new_callable=AsyncMock) as publish:
        await offer("b" * 32, 3)
        await call(hass, "terminate_game", device_id,
                   require_restriction=True, show_restriction_popup=True)
        assert publish.await_count == 1
        command = json.loads(publish.call_args.args[2])
        result = {"version": 1, "device_id": "pc1",
                  "request_id": command["request_id"], "outcome": "terminated"}
        send(hass, "pc1", "state/terminate_result",
             result | {"request_id": "f" * 32})
        await hass.async_block_till_done()
        assert publish.await_count == 1
        send(hass, "pc1", "state/terminate_result", result)
        await hass.async_block_till_done()
        assert publish.await_count == 2
        assert publish.call_args.args[1] == "SmartHouse/Gaming/pc1/ui/popup"
        view = json.loads(publish.call_args.args[2])["view"]
        assert view["remaining_seconds"] is None
        assert view["progress_percent"] is None
        assert view["buttons"] == [{"id": "ok", "text": "OK", "color": "neutral"}]
        if reason == "schedule":
            assert start in view["description"] and end in view["description"]
        elif reason in ("daily", "weekly"):
            assert "0 min" in view["description"]
            assert reason in view["description"].lower()
        else:
            assert "parent" in view["description"].lower()
        send(hass, "pc1", "state/terminate_result", result)
        await hass.async_block_till_done()
        assert publish.await_count == 2

        # A fresh blocked launch may be attempted again, but a rejection
        # consumes its request and cannot later be upgraded to a success.
        await offer("c" * 32, 4)
        await call(hass, "terminate_game", device_id,
                   require_restriction=True, show_restriction_popup=True)
        second = json.loads(publish.call_args.args[2])
        rejected = result | {"request_id": second["request_id"], "outcome": "rejected"}
        send(hass, "pc1", "state/terminate_result", rejected)
        send(hass, "pc1", "state/terminate_result", rejected | {"outcome": "terminated"})
        await hass.async_block_till_done()
        assert publish.await_count == 3
    assert await hass.config_entries.async_unload(entry.entry_id)
