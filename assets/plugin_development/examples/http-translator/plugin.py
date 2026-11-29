"""Template for a JSON HTTP translation service; see docs/plugin-sdk-guide.md."""

from renpylens_sdk import TranslatorPlugin, TranslationResult, to_dict


class Plugin(TranslatorPlugin):
    def translate_batch(self, entries, context):
        key = context.settings["api_key"]
        response = context.http.post(
            context.settings["url"],
            headers={"Authorization": f"Bearer {key}"} if key else {},
            json={
                "source_lang": context.source_lang,
                "target_lang": context.target_lang,
                "game_title": context.game_title,
                "entries": [to_dict(entry) for entry in entries],
            },
        )
        return [TranslationResult(item["id"], item["translation"])
                for item in response.json()["translations"]]
