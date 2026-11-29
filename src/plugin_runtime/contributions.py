"""Normalize manifest contributions once; all consumers use this registry."""
from urllib.parse import quote


def external_contributions(manifest):
    def identity(value): return 'plugin:'+quote(manifest.id,safe='')+':'+quote(value,safe='')
    from .bundled import ui_metadata
    _, ui = ui_metadata(manifest)
    toolbar=ui.get('toolbar',[{'command':row['id'],'name':row['name']} for row in manifest.commands if row.get('scope','workbench')=='workbench'])
    actions=[*ui.get('actions',[]),*[dict(row,placement='home') for row in ui.get('home_actions',[])],
             *[dict(row,id=row.get('id',row['command']),placement='workbench') for row in toolbar]]
    sections=ui.get('sections',[{'id':row['id'],'placement':'workbench','panel':row['id']} for row in ui.get('panels',[])])
    return {
        'actions':[{'id':identity(row['id']),'name':row['name'],'placement':row['placement'],
            **({'command_id':row['command']} if 'command' in row else {'window_id':row['window']})} for row in actions],
        'sections':[{'id':identity(row['id']),'placement':row['placement'],'panel_id':row['panel']} for row in sections],
        'pages':[{'id':identity(row['id']),'page_id':row['id'],'name':row['name'],'kind':'external'} for row in ui.get('pages',[])],
        'home_actions':[{'id':identity(row['id']),'window_id':row['window'],'name':row['name']}
                        for row in ui.get('home_actions',[])],
        'panels':[{'id':identity(row['id']),'panel_id':row['id'],'name':row['name']} for row in ui.get('panels',[])],
        'toolbar':[{'id':identity(row.get('id',row['command'])),'command_id':row['command'],'name':row['name']}
                   for row in toolbar],
        'commands':[{'id':identity(row['id']),'command_id':row['id'],'name':row['name']} for row in manifest.commands],
        'settings':[{**row,'id':identity(row['id'])} for row in ui.get('settings',
            [{'id':'settings','name':manifest.name,'fields':[field['id'] for field in manifest.settings]}] if manifest.settings else [])],
        'shortcuts':[{'id':identity(row['id']),'command_id':row['command'],'label':row['name'],
                      'group':manifest.name,'scope':row.get('scope','application'),'default':row['keys'],
                      'allow_in_input':row.get('allow_in_input',False),'conflicts_with':[]} for row in ui.get('shortcuts',[])],
    }
