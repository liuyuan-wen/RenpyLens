# HTTP translator

Configure a translation endpoint, enable the plugin and select **HTTP JSON translator**. The endpoint receives language fields, the game title and an array of `entries` in JSON. It returns a `translations` array of objects with `id` and `translation` fields. Keep each ID from the request so the host can match the responses.

Provide your own server. The plugin uses the SDK HTTP client and sends the optional API key in the authorization header.
