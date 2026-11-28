def obsolete_discovery_topics(device_id, prefix):
    # Exact HAL-owned native discovery topics, retired during synchronization.
    old = {'sensor': ('remaining', 'played', 'game', 'current_game', 'active_game', 'uptime'),
           'binary_sensor': ('active', 'allowed', 'in_game', 'gaming_active'),
           'switch': ('enabled', 'unlimited'),
           'number': ('minutes',),
           'button': ('add15', 'add30', 'add60', 'reset', 'lock_pc', 'terminate_game')}
    return [f'{prefix}/{component}/smarthouse_gaming_{device_id}_{key}/config'
            for component, keys in old.items() for key in keys]
