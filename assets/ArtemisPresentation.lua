-- Repaint native message surfaces from their retained rendering tags. No
-- interpreter, story, wait, audio or input command is replayed.
do
  local G = _G
  local previous = rawget(G, '__renpylens_presentation')
  if previous and previous.attach_id ~= G.__renpylens_attach_id then previous.close() previous=nil end
  if not previous then
    local P = {attach_id=G.__renpylens_attach_id, enabled=false, units={}, ids={}, inputs={}, filters={},
      serial=0, version=0, signature='', outbox={}, ready=false, busy=false}
    G.__renpylens_presentation = P
    local function json(v, key)
      if type(v)=='string' then
        return '"'..v:gsub('.',function(c) return string.format('\\u%04x',string.byte(c)) end)..'"'
      elseif type(v)=='number' or type(v)=='boolean' then return tostring(v)
      elseif type(v)~='table' then return 'null' end
      local values={}
      if #v>0 or key=='units' or key=='applied_unit_ids' then
        for _,item in ipairs(v) do values[#values+1]=json(item) end
        return '['..table.concat(values,',')..']'
      end
      for name,item in pairs(v) do values[#values+1]=json(name)..':'..json(item,name) end
      table.sort(values)
      return '{'..table.concat(values,',')..'}'
    end
    local function emit(kind, data)
      data=data or {} data.type=kind P.outbox[#P.outbox+1]=json(data)
    end
    function P.take()
      local result={}
      for _,packet in ipairs(P.outbox) do result[#result+1]=json(packet) end
      P.outbox={}
      return '['..table.concat(result,',')..']'
    end
    local function native(tag)
      return e:tag(tag)
    end
    local repaint=false
    local function flush()
      if repaint then
        repaint=false
        -- Retained message edits update the back buffer. A waiting dialogue
        -- does not present it until input unless the edit also requests flip.
        native{'flip'}
      end
    end
    local prefix='t.rl_presentation'
    local function query(system,id)
      -- Deleting the parent variable leaves its child keys intact in Artemis.
      -- Invalid layer queries do not write anything, so clear the fields that
      -- this query consumes before asking the native runtime.
      if system=='get_layer_info' then
        for _,key in ipairs({'visible','alpha','width','height'}) do native{'var',name=prefix..'.'..key,data='0',writelocal='1'} end
      else
        for i=0,P.last_tag_count or 0 do native{'var',name=prefix..'.'..i,data='0',writelocal='1'} end
      end
      native{'var',name=prefix,system=system,id=id,allfont='1',writelocal='1'}
    end
    local function property(name) return e:var(prefix..'.'..name) end
    local function visible(id)
      local at=id
      while at~='' do
        query('get_layer_info',at)
        if property('visible')=='0' or property('alpha')=='0' then return false end
        at=at:match('^(.*)%.[^.]+$') or ''
      end
      return true
    end
    local function tags_for(id)
      query('get_message_tags',id)
      local result={}
      for i=0,65535 do
        local value=property(tostring(i))
        if not value or value=='0' then break end
        result[#result+1]=value
      end
      P.last_tag_count=#result
      return result
    end
    local function utf8(value)
      -- Native variables retain CP932 in older players, while newer content
      -- can supply UTF-8. Keep the native bytes in the restoration snapshot.
      local i=1
      while i<=#value do
        local c=value:byte(i)
        local n=c<128 and 0 or c>=194 and c<=223 and 1 or c>=224 and c<=239 and 2 or c>=240 and c<=244 and 3
        if not n then return e:convertEncoding{from='sjis',to='utf8',source=value} end
        for j=1,n do
          local next=value:byte(i+j)
          if not next or next<128 or next>191 then return e:convertEncoding{from='sjis',to='utf8',source=value} end
        end
        i=i+n+1
      end
      return value
    end
    local function source_of(tags)
      local parts={}
      for _,tag in ipairs(tags) do
        if tag:sub(1,11)=='print,data,' then parts[#parts+1]=tag:sub(12)
        elseif tag=='rt' or tag:sub(1,3)=='rt,' then parts[#parts+1]='\n' end
      end
      return utf8(table.concat(parts)):gsub('^%s+',''):gsub('%s+$','')
    end
    local function split(value)
      local fields={}
      for item in (value..','):gmatch('(.-),') do fields[#fields+1]=item end
      return fields
    end
    local function typography(tags)
      local family,current,stack
      stack={}
      for _,tag in ipairs(tags) do
        if tag:sub(1,11)=='print,data,' and tag:sub(12):find('%S') then
          if not current or family and family~=current then return nil end
          family=current
        elseif tag=='/font' then
          current=table.remove(stack) or nil
          if current==false then current=nil end
        elseif tag:sub(1,5)=='font,' then
          local fields=split(tag)
          local face,replace
          for i=2,#fields-1,2 do
            if fields[i]=='face' and fields[i+1]~='' then
              face=utf8(fields[i+1])
            elseif fields[i]=='stack' then
              replace=fields[i+1]=='0'
            end
          end
          if not replace then stack[#stack+1]=current or false end
          current=face or current
        end
      end
      if not family then return nil end
      local file=not family:match('^[/\\]') and not family:match('^%a:') and family or nil
      return {font={id='artemis:'..family,family=family,file=file}}
    end
    local function single_face(unit)
      if unit.single_face then return unit.single_face end
      local best, score=nil,-2
      for _,face in ipairs(unit.fallback_fonts or {}) do
        local covered=face.coverage and face.coverage.covered_count or -1
        if covered>score then best,score=face,covered end
      end
      return best
    end
    local function draw(id, tags, translation, face, scale, measure)
      local pieces, total={},0
      for _,tag in ipairs(tags) do
        if tag:sub(1,11)=='print,data,' then total=total+#utf8(tag:sub(12)) end
      end
      local used,position=0,1
      native{'chgmsg',id=id,layered='1'}
      if measure then native{'lyprop',id=id,visible='0'} end
      native{'rp'}
      local firstfont=true
      for _,raw in ipairs(tags) do
        local command
        if raw:sub(1,11)=='print,data,' then
          local text=raw:sub(12)
          if translation then
            used=used+#utf8(text)
            local ending=math.floor(#translation*used/math.max(1,total))
            while ending<#translation and translation:byte(ending+1)>=128 and translation:byte(ending+1)<=191 do ending=ending+1 end
            text=translation:sub(position,ending) position=ending+1
          end
          command={'print',data=text}
        else
          local fields=split(raw)
          local name=fields[1]
          if name=='font' or name=='/font' or name=='ruby' or name=='/ruby' or name=='rt' or name=='indent' or name=='/indent' then
            command={name}
            for i=2,#fields-1,2 do command[fields[i]]=fields[i+1] end
            if name=='font' then
              if firstfont then command.stack='0' firstfont=false end
              if translation and face then command.face=face.path:gsub('\\','/') end
              if scale and tonumber(command.size) then command.size=tostring(math.floor(tonumber(command.size)*scale)) end
              -- Measure all lines, including those the original message box
              -- would clip. Retained layer dimensions alone omit that tail.
              if measure then command.height='65536' end
            end
          end
        end
        if command then native(command) end
      end
      local width,height
      if measure then
        native{'var',name=prefix..'_width',system='get_message_layer_width',writelocal='1'}
        native{'var',name=prefix..'_height',system='get_message_layer_height',writelocal='1'}
        width=tonumber(e:var(prefix..'_width')) or 0
        height=tonumber(e:var(prefix..'_height')) or 0
      end
      native{'/chgmsg'}
      return width,height
    end
    local function render(id, tags, translation, face)
      local scale
      if translation then
        local width,height,size
        for _,raw in ipairs(tags) do
          local fields=split(raw)
          if fields[1]=='print' then break end
          if fields[1]=='font' then
            for i=2,#fields-1,2 do
              if fields[i]=='width' then width=tonumber(fields[i+1]) or width end
              if fields[i]=='height' then height=tonumber(fields[i+1]) or height end
              if fields[i]=='size' then size=tonumber(fields[i+1]) or size end
            end
          end
        end
        if width and height and size and width>0 and height>0 and size>0 then
          local probe='__renpylens_measure'
          local function fits(candidate)
            local w,h=draw(probe,tags,translation,face,candidate/size,true)
            return w<=width and h<=height
          end
          if not fits(size) then
            local lo,hi=math.min(14,math.floor(size)),math.floor(size)-1
            local best=lo
            while lo<=hi do
              local middle=math.floor((lo+hi)/2)
              if fits(middle) then best=middle lo=middle+1 else hi=middle-1 end
            end
            scale=best/size
          end
          native{'lydel',id=probe}
        end
      end
      draw(id,tags,translation,face,scale)
      repaint=true
    end
    local function restore(slot)
      if slot.applied and table.concat(tags_for(slot.id),'\0')==slot.applied then
        render(slot.id,slot.tags)
      end
      slot.applied=nil
    end
    function P.clear()
      P.busy=true
      for _,slot in pairs(P.units) do restore(slot) end
      P.busy=false P.units={} P.signature='' flush()
    end
    local function remember(id)
      if id and id~='' and id~='0' then P.ids[tostring(id)]=true end
    end
    local function notice(name,tag)
      if P.busy then return end
      if name=='chgmsg' or name=='lyprop' then remember(tag.id)
      elseif name=='lyedit' then P.inputs[tostring(tag.id)]=true
      elseif name=='lydel' and tag.id then
        local root=tostring(tag.id)
        for id in pairs(P.ids) do
          if id==root or id:sub(1,#root+1)==root..'.' then P.ids[id]=nil P.units[id]=nil P.inputs[id]=nil end
        end
      end
    end
    function P.observe(events)
      for _,event in ipairs(events) do notice(event.name,event) end
    end
    local function discover(value,seen,depth)
      if type(value)~='table' or seen[value] or depth>6 then return end
      seen[value]=true
      for key,item in pairs(value) do
        if type(item)=='string' and item:match('^%d+[%w_.%-]*$') then remember(item)
        elseif type(item)=='table' then discover(item,seen,depth+1) end
      end
    end
    function P.snapshot()
      if not P.ready then return end
      P.busy=true
      remember(e:var('s.current_message_layer'))
      if mw_getmsgid then
        for _,kind in ipairs({'adv','sub','name'}) do local ok,id=pcall(mw_getmsgid,kind) if ok then remember(id) end end
      end
      local seen={}
      for _,value in ipairs({scr or {},btn or {},game or {}}) do discover(value,seen,0) end
      local found,units={},{}
      for id in pairs(P.ids) do
        if not P.inputs[id] and visible(id) then
          local tags=tags_for(id)
          local signature=table.concat(tags,'\0')
          local old=P.units[id]
          local slot=old
          if not slot or signature~=slot.applied and signature~=slot.original then
            P.serial=P.serial+1
            slot={id=id,tags=tags,source=source_of(tags),original=signature,revision=P.serial}
          end
          if slot.source~='' then
            found[id]=slot
            slot.role=(mw_getmsgid and id==mw_getmsgid('adv')) and 'dialogue' or 'interface'
            units[#units+1]={id=id,source=slot.source,revision=slot.revision,role=slot.role,typography=typography(slot.tags)}
          end
        end
      end
      for id,slot in pairs(P.units) do if not found[id] then restore(slot) end end
      P.units=found P.busy=false flush()
      table.sort(units,function(a,b) return a.id<b.id end)
      local signature=json(units,'units')
      if signature~=P.signature then
        P.signature=signature P.version=P.version+1
        emit('presentation_snapshot',{version=P.version,units=units})
      end
    end
    local function install()
      if P.ready or not e or type(tags)~='table' then return end
      G.__renpylens_native_tag=e.tag
      P.ready=true
      for _,name in ipairs({'chgmsg','lyprop','print','rp','lydel','lyedit'}) do
        local original=tags[name]
        local fn=function(engine,tag)
          notice(name,tag)
          return original and original(engine,tag) or 0
        end
        P.filters[name]={original=original,applied=fn,owner=tags}
        tags[name]=fn
      end
      emit('presentation_ready')
    end
    function P.poll()
      install()
      if P.enabled then P.snapshot() end
    end
    function P.command(command)
      local applied=command.action=='apply' and {} or nil
      local gaps={}
      local ok,failure=pcall(function()
        if command.action=='mode' then
          if command.mode=='overlay' then P.clear() end
          P.enabled=command.mode=='embedded' P.signature='' P.snapshot()
        elseif command.action=='snapshot' then P.signature='' P.snapshot()
        elseif command.action=='clear' then P.clear() P.snapshot()
        elseif command.action=='invalidate_ui' then
          P.busy=true
          for _,slot in pairs(P.units) do if slot.role~='dialogue' then restore(slot) end end
          P.busy=false P.signature='' P.snapshot()
        elseif command.action=='apply' and P.enabled then
          P.snapshot() P.busy=true
          for _,unit in ipairs(command.units or {}) do
            local slot=P.units[unit.id]
            if slot and slot.source==unit.source and slot.revision==unit.revision then
              local face=single_face(unit)
              local coverage=face and face.coverage or unit.coverage
              if coverage and #coverage.missing_chars>0 then gaps[unit.id]=coverage.missing_chars end
              render(slot.id,slot.tags,unit.translation,face)
              slot.applied=table.concat(tags_for(slot.id),'\0')
              applied[#applied+1]=slot.id
            end
          end
          P.busy=false flush()
        else error('Unknown presentation command') end
      end)
      P.busy=false
      if not ok and applied then applied={} end
      emit('presentation_result',{request_id=command.request_id,mode=P.enabled and 'embedded' or 'overlay',
        error=not ok and tostring(failure) or '',applied_unit_ids=applied,font_gaps=gaps})
    end
    function P.close()
      P.clear() P.enabled=false
      for name,filter in pairs(P.filters) do
        if filter.owner[name]==filter.applied then filter.owner[name]=filter.original end
      end
      P.filters={} P.ready=false
    end
  end
end
