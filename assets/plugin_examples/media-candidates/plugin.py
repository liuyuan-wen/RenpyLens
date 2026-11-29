"""Minimal host-owned gallery submission; no database or cache writes."""
from renpylens_sdk import CommandPlugin, MediaCandidate


class Plugin(CommandPlugin):
    def run(self, command_id, context):
        result = context.media.submit([
            MediaCandidate(url=context.inputs["url"], kind="cover", label=context.game_title),
        ])
        context.log(f"Submitted {result['submitted']} image candidate(s)")
