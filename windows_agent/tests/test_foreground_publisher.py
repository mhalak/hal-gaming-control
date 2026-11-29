"""The retired game-name publisher must not exist in the live bridge."""
from gaming_control.mqtt_bridge import Bridge


def test_retired_named_game_telemetry_has_no_publisher():
    assert not hasattr(Bridge, "publish_foreground")
    assert not hasattr(Bridge, "_foreground_pair")
