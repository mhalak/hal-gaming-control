"""Only explicit lock commands use the non-targeted dispatcher."""
from unittest.mock import patch

import pytest

from gaming_control.agent import execute


def test_explicit_lock_dispatch():
    with patch('gaming_control.agent.lock_active_session') as lock:
        execute('lock_pc')
        lock.assert_called_once_with()


@pytest.mark.parametrize("command", ["terminate_game", "reset", "unexpected"])
def test_retired_mass_termination_and_unknown_commands_are_rejected(command):
    with patch('gaming_control.agent.lock_active_session') as lock:
        with pytest.raises(ValueError, match="Unknown command"):
            execute(command)
        lock.assert_not_called()
