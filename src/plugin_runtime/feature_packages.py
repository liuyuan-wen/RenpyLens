"""Official optional feature providers installed in the portable profile."""

FEATURE_OWNERS = {
    'translation.prefetch': 'renpylens-story.prefetch',
    'translation.names': 'renpylens-automatic.names',
    'presentation.embedded': 'renpylens-embedded.mode',
    'fonts.adaptation': 'renpylens-font.adaptation',
}
FEATURE_PLUGIN_IDS = frozenset(FEATURE_OWNERS.values())
BUILTIN_CHANNEL_ID = 'renpylens-channel.builtin'
REQUIRED_PLUGINS = frozenset({BUILTIN_CHANNEL_ID})
NATIVE_PLUGIN_IDS = FEATURE_PLUGIN_IDS | REQUIRED_PLUGINS
GAME_TOOL_LEGACY_FOLDERS = {'renpylens-tools.renpy': 'renpy-tools', 'renpylens-tools.rpgmaker': 'rpgmaker-tools'}
GAME_TOOL_PLUGIN_IDS = frozenset(GAME_TOOL_LEGACY_FOLDERS)
PREINSTALLED_PLUGIN_IDS = NATIVE_PLUGIN_IDS | GAME_TOOL_PLUGIN_IDS
