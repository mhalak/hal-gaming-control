from gaming_control.discovery import obsolete_discovery_topics


def test_retirement_is_exact_device_scoped_and_supports_legacy_prefix():
    for prefix in ("homeassistant", "custom/ha"):
        topics = set(obsolete_discovery_topics("pc1", prefix))
        for component, key in (
            ("sensor", "uptime"), ("button", "lock_pc"),
            ("button", "terminate_game"), ("sensor", "current_game"),
            ("sensor", "active_game"), ("binary_sensor", "in_game"),
            ("binary_sensor", "gaming_active"),
        ):
            assert f"{prefix}/{component}/smarthouse_gaming_pc1_{key}/config" in topics
        assert topics.isdisjoint(obsolete_discovery_topics("pc2", prefix))
        assert all("+" not in topic and "#" not in topic for topic in topics)
