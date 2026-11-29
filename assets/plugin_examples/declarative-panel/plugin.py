class Plugin:
    def run(self, command_id, context):
        result = []
        limit = int(context.settings.get("limit", 200))
        suffix = context.inputs.get("suffix", "")
        for batch in context.texts.iter_entries("cached", batch_size=min(limit, 200)):
            for entry in batch:
                context.check_cancelled()
                result.append({"id":entry.id, "source":entry.source, "translation":entry.translation + suffix})
                if len(result) >= limit:
                    break
            context.progress(len(result), limit)
            if len(result) >= limit:
                break
        return result
