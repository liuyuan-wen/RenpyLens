# Settings provider

This advanced example implements the public settings service. It validates fields and submits them through `kernel.configuration` using the current revision.

Use a test profile to enable and bind the provider, then restart to load it. The example implements minimal validation and English localization. A production replacement needs validation and localization for all fields it provides.
