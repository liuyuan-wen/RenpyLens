class Plugin:
    def run(self, command_id, context):
        message = context.config.get()['message']
        context.data_dir.joinpath('note.txt').write_text(message, encoding='utf-8')
        context.progress(1, 1, 'Saved')
        return {'message': message}
