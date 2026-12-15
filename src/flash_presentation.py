"""AVM1 native TextField display mirrors and its bounded form control wire."""
import html
import json
from html.parser import HTMLParser
from urllib.parse import urlencode

from flash_avm1 import Code, action, call, function, global_call, join, local, member, push, set_member, var


def rich_text(markup, translation, family=''):
    class Runs(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=False)
            self.runs = []
        def handle_starttag(self, tag, attrs):
            if tag.lower() == 'font' and family:
                attrs = [(key,value) for key,value in attrs if key.lower() != 'face']+ [('face',family)]
                self.runs.append((False,'<font'+''.join(' '+key+'="'+html.escape(value or '',quote=True)+'"' for key,value in attrs)+'>'))
            else:self.runs.append((False,self.get_starttag_text()))
        def handle_endtag(self, tag):self.runs.append((False,'</'+tag+'>'))
        def handle_data(self, data):self.runs.append((True,data))
        def handle_entityref(self, name):self.runs.append((True,html.unescape('&'+name+';')))
        def handle_charref(self, name):self.runs.append((True,html.unescape('&#'+name+';')))
    parser = Runs();parser.feed(markup)
    length = sum(len(value) for text,value in parser.runs if text)
    consumed = position = 0
    result = []
    for text,value in parser.runs:
        if not text:result.append(value);continue
        consumed += len(value)
        end = len(translation)*consumed//max(1,length)
        result.append(html.escape(translation[position:end]));position = end
    return ''.join(result)


def control_packet(message):
    from fonts.presentation import select_single_face
    from renpylens_semantics.font_coverage import requires_glyph
    fields = {key:message.get(key,'') for key in ('session_id','request_id','action','mode')}
    units = message.get('units',[])
    fields['count'] = len(units)
    for index,unit in enumerate(units):
        face = unit.get('single_face')
        requested = unit.get('fallback_fonts') or []
        fonts = [row for row in requested if not row.get('private')]
        rejected = (face and face.get('private')) or len(fonts) != len(requested)
        if face and face.get('private'):
            face = None
        if not face and fonts:
            if all(row.get('path') for row in fonts):
                face = select_single_face(unit['translation'],fonts)
            else:
                face = max(fonts,key=lambda row:row.get('coverage',{}).get('covered_count',-1))
        family = face['family'] if face else ''
        coverage = (face or {}).get('coverage') or ({} if rejected else unit.get('coverage',{}))
        missing = coverage.get('missing_chars',[])
        if rejected and not coverage:
            missing = sorted(set(filter(requires_glyph, unit['translation'])))
        fields['gap'+str(index)] = (json.dumps(unit['id'])+':'+json.dumps(missing)) if missing or coverage.get('needs_fallback') else ''
        for key in ('id','revision','source'):
            fields[key+str(index)] = unit[key]
        fields['translation'+str(index)] = rich_text(unit['markup'],unit['translation'],family) if unit.get('markup') else unit['translation']
        fields['html'+str(index)] = 'true' if unit.get('markup') else 'false'
        fields['font'+str(index)] = family
    return urlencode(fields).encode('ascii')


def presentation_actions(session_id):
    root, entry = var('_root'), var('entry')
    registry = member(root,'__renpylens_fields')
    field, mirror = member(entry,'field'), member(entry,'mirror')
    tick = member(root,'__renpylens_tick')

    def increment(name):
        return set_member(root,name,member(root,name)+push(1)+action(0x47))

    def send(kind, fields=push('')):
        prefix = json.dumps(dict(type=kind,engine='flash_avm1',protocol_version=3,session_id=session_id,graph_id=session_id),separators=(',',':'))[:-1]
        return increment('__renpylens_seq')+call(member(root,'__renpylens_socket'),'send',join(
            push(prefix+',"event_seq":'),member(root,'__renpylens_seq'),fields,push('}')))+action(0x17)

    restore = Code()
    restore.jump('done',mirror+action(0x12))
    restore.jump('remove',member(field,'_alpha')+push(0)+action(0x49)+action(0x12))
    restore.add(set_member(field,'_alpha',member(entry,'alpha')))
    restore.label('remove')
    restore.add(call(mirror,'removeTextField')+action(0x17))
    restore.add(set_member(entry,'mirror',push(None)))
    restore.label('done')
    restore.add(push(None)+action(0x3E))

    collect = Code()
    collect.add(local('entry',member(var('field'),'__renpylens_entry')))
    collect.jump('exists',entry)
    collect.add(increment('__renpylens_field_serial'))
    collect.add(local('entry',push(0)+push('Object')+action(0x40)))
    collect.add(set_member(entry,'id',member(root,'__renpylens_field_serial')))
    collect.add(set_member(entry,'revision',push(0)))
    collect.add(set_member(entry,'field',var('field')))
    collect.add(set_member(var('field'),'__renpylens_entry',entry))
    collect.add(registry+member(entry,'id')+entry+action(0x4F))
    collect.label('exists')
    collect.jump('same',member(entry,'raw')+member(field,'text')+action(0x49))
    collect.add(call(root,'__renpylens_restore_field',entry)+action(0x17))
    collect.add(set_member(entry,'raw',member(field,'text')))
    collect.add(set_member(entry,'revision',member(entry,'revision')+push(1)+action(0x47)))
    collect.label('same')
    collect.add(local('font',member(call(field,'getTextFormat'),'font')))
    collect.jump('font_same',member(entry,'font')+var('font')+action(0x49))
    collect.add(set_member(entry,'font',var('font')))
    collect.add(set_member(entry,'revision',member(entry,'revision')+push(1)+action(0x47)))
    collect.label('font_same')
    collect.add(set_member(entry,'seen',tick))
    collect.jump('snapshot',mirror+action(0x12))
    collect.jump('geometry',member(field,'_alpha')+push(0)+action(0x49))
    collect.add(set_member(entry,'alpha',member(field,'_alpha')))
    collect.add(set_member(field,'_alpha',push(0)))
    collect.label('geometry')
    for name in ('_x','_y','_width','_height','_rotation','_xscale','_yscale','_visible'):
        collect.add(set_member(mirror,name,member(field,name)))
    collect.add(set_member(mirror,'_alpha',member(entry,'alpha')))
    collect.label('snapshot')
    collect.add(set_member(root,'__renpylens_unit_json',join(member(root,'__renpylens_unit_json'),
        push('{"id":"'),member(entry,'id'),push('","revision":'),member(entry,'revision'),
        push(',"source_uri":"'),global_call('escape',member(entry,'raw')),
        push('","markup_uri":"'),global_call('escape',member(field,'htmlText')),
        push('","font_uri":"'),global_call('escape',var('font')),push('"},'))))
    collect.add(push(None)+action(0x3E))

    finish = Code()
    finish.jump('done',member(root,'__renpylens_embedded')+action(0x12))
    finish.add(registry+action(0x55))
    finish.label('loop')
    finish.add(action(0x87,b'\x00'))
    finish.jump('end_loop',push(None)+action(0x49))
    finish.add(local('entry',registry+action(0x96,b'\x04\x00')+action(0x4E)))
    finish.jump('loop',member(entry,'seen')+tick+action(0x49))
    finish.add(call(root,'__renpylens_restore_field',entry)+action(0x17))
    finish.add(set_member(field,'__renpylens_entry',push(None)))
    finish.add(registry+member(entry,'id')+action(0x3A)+action(0x17))
    finish.jump('loop')
    finish.label('end_loop')
    finish.add(local('units',member(root,'__renpylens_unit_json')))
    finish.jump('done',member(root,'__renpylens_embedded')+action(0x12))
    finish.add(local('signature',join(var('units'),push(':'),member(root,'__renpylens_unwritable_text'))))
    finish.jump('done',var('signature')+member(root,'__renpylens_units_last')+action(0x49))
    finish.add(set_member(root,'__renpylens_units_last',var('signature')))
    finish.add(increment('__renpylens_presentation_version'))
    finish.add(send('presentation_snapshot',join(push(',"version":'),member(root,'__renpylens_presentation_version'),
        push(',"overlay_required":'),member(root,'__renpylens_unwritable_text'),push(',"units":['),
        call(var('units'),'substring',push(0),member(var('units'),'length')+push(1)+action(0x0B)),push(']'))))
    finish.label('done')
    finish.add(push(None)+action(0x3E))

    clear = Code()
    clear.add(registry+action(0x55))
    clear.label('loop')
    clear.add(action(0x87,b'\x00'))
    clear.jump('done',push(None)+action(0x49))
    clear.add(call(root,'__renpylens_restore_field',registry+action(0x96,b'\x04\x00')+action(0x4E))+action(0x17))
    clear.jump('loop')
    clear.label('done')
    clear.add(set_member(root,'__renpylens_units_last',push(None)))
    clear.add(push(None)+action(0x3E))

    command = Code()
    command.add(local('message',push(0)+push('LoadVars')+action(0x40)))
    message = var('message')
    command.add(call(message,'decode',var('data'))+action(0x17))
    command.jump('done',member(message,'session_id')+push(session_id)+action(0x49)+action(0x12))
    command.add(local('kind',member(message,'action')))
    command.add(local('gaps',push('')))
    command.jump('apply',var('kind')+push('apply')+action(0x49))
    command.jump('mode',var('kind')+push('mode')+action(0x49))
    command.jump('clear',var('kind')+push('clear')+action(0x49))
    command.jump('snapshot')
    command.label('mode')
    command.add(set_member(root,'__renpylens_embedded',member(message,'mode')+push('embedded')+action(0x49)))
    command.label('clear')
    command.add(call(root,'__renpylens_clear_fields')+action(0x17))
    command.label('snapshot')
    # An explicit snapshot also resumes a detached host on this same socket.
    # Mode/clear commands retain their ordinary snapshot-only behavior.
    command.jump('poll',var('kind')+push('snapshot')+action(0x49)+action(0x12))
    command.add(send('hook_ready'))
    command.add(send('presentation_ready'))
    command.add(set_member(root,'__renpylens_last',push(None)))
    command.add(set_member(root,'__renpylens_candidate',push(None)))
    command.label('poll')
    command.add(set_member(root,'__renpylens_units_last',push(None)))
    command.add(call(root,'__renpylens_poll')+action(0x17))
    command.jump('ack')
    command.label('apply')
    command.jump('ack',member(root,'__renpylens_embedded')+action(0x12))
    command.add(local('i',push(0)))
    command.label('apply_loop')
    command.jump('ack',var('i')+global_call('Number',member(message,'count'))+action(0x48)+action(0x12))
    def param(name):return message+join(push(name),var('i'))+action(0x4E)
    command.add(local('entry',registry+param('id')+action(0x4E)))
    command.jump('next',entry+action(0x12))
    for left,right in [(member(entry,'seen'),tick),(member(entry,'revision'),global_call('Number',param('revision'))),
                       (member(entry,'raw'),param('source')),(member(field,'text'),member(entry,'raw'))]:
        command.jump('next',left+right+action(0x49)+action(0x12))
    command.add(call(root,'__renpylens_restore_field',entry)+action(0x17))
    command.add(local('parent',member(field,'_parent')))
    command.add(local('name',join(push('__renpylens_display_'),member(entry,'id'))))
    command.add(call(var('parent'),'createTextField',var('name'),call(var('parent'),'getNextHighestDepth'),push(0),push(0),member(field,'_width'),member(field,'_height'))+action(0x17))
    command.add(set_member(entry,'mirror',var('parent')+var('name')+action(0x4E)))
    command.add(set_member(mirror,'__renpylens_display_field',push(True)))
    for name in ('multiline','wordWrap','border','borderColor','background','backgroundColor'):
        command.add(set_member(mirror,name,member(field,name)))
    command.add(set_member(mirror,'selectable',push(False)))
    command.add(set_member(mirror,'embedFonts',member(field,'embedFonts')))
    command.add(local('format',call(field,'getTextFormat')))
    command.jump('format',param('font')+push('')+action(0x49))
    command.add(set_member(var('format'),'font',param('font')))
    command.add(set_member(mirror,'embedFonts',push(False)))
    command.label('format')
    command.add(call(mirror,'setNewTextFormat',var('format'))+action(0x17))
    command.jump('plain',param('html')+push('true')+action(0x49)+action(0x12))
    command.add(set_member(mirror,'html',push(True)))
    command.add(set_member(mirror,'htmlText',param('translation')))
    command.jump('geometry')
    command.label('plain')
    command.add(set_member(mirror,'text',param('translation')))
    command.label('geometry')
    command.add(set_member(entry,'alpha',member(field,'_alpha')))
    command.add(set_member(field,'_alpha',push(0)))
    for name in ('_x','_y','_width','_height','_rotation','_xscale','_yscale','_visible'):
        command.add(set_member(mirror,name,member(field,name)))
    command.add(set_member(mirror,'_alpha',member(entry,'alpha')))
    command.jump('next',param('gap')+action(0x12))
    command.jump('gap',var('gaps')+push('')+action(0x49))
    command.add(local('gaps',join(var('gaps'),push(','))))
    command.label('gap')
    command.add(local('gaps',join(var('gaps'),param('gap'))))
    command.label('next')
    command.add(local('i',var('i')+push(1)+action(0x47)))
    command.jump('apply_loop')
    command.label('ack')
    command.add(local('mode',push('overlay')))
    command.jump('send',member(root,'__renpylens_embedded')+action(0x12))
    command.add(local('mode',push('embedded')))
    command.label('send')
    command.add(send('presentation_result',join(push(',"request_id_uri":"'),global_call('escape',member(message,'request_id')),
        push('","error":"","mode":"'),var('mode'),push('","font_gaps":{'),var('gaps'),push('}'))))
    command.label('done')
    command.add(push(None)+action(0x3E))

    setup = b''
    for name,params,body in [('restore_field',['entry'],restore),('collect_field',['field'],collect),
                             ('finish_fields',[],finish),('clear_fields',[],clear)]:
        setup += set_member(root,'__renpylens_'+name,function(params,body.finish()))
    setup += set_member(root,'__renpylens_fields',push(0)+push('Object')+action(0x40))
    for name in ('field_serial','presentation_version'):
        setup += set_member(root,'__renpylens_'+name,push(0))
    setup += set_member(member(root,'__renpylens_socket'),'onData',function(['data'],command.finish()))
    return dict(setup=setup,ready=send('hook_ready')+send('presentation_ready'),clear=call(root,'__renpylens_clear_fields')+action(0x17),
                collect=call(root,'__renpylens_collect_field',var('child'))+action(0x17),
                start=set_member(root,'__renpylens_unit_json',push(''))+set_member(root,'__renpylens_unwritable_text',push(False)),
                finish=call(root,'__renpylens_finish_fields')+action(0x17))
