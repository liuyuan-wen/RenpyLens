-- Runs in the game's existing Lua state; never evaluates scripts for scanning.
do
  local G = _G
  local state = rawget(G, '__renpylens_state') or {visit=0, originals={}}
  if state.attach_id ~= G.__renpylens_attach_id then
    state.last_display = nil
    state.attach_id = G.__renpylens_attach_id
  end
  G.__renpylens_state = state
  local control = {true}
  state.control = control
  local out = rawget(G, '__renpylens_print') or print
  G.__renpylens_print = out
  local function json(v, seen)
    local t = type(v)
    if t == 'string' then
      -- Game strings may independently use UTF-8 or CP932 (including names).
      -- Escape every byte so the receiver can decode each string separately.
      return '"'..v:gsub('.', function(c)
        return string.format('\\u%04x', string.byte(c))
      end)..'"'
    elseif t == 'number' or t == 'boolean' then return tostring(v)
    elseif t ~= 'table' then return 'null' end
    seen = seen or {}
    if seen[v] then return 'null' end
    seen[v] = true
    local a, n = {}, #v
    if n > 0 then
      for i=1,n do a[#a+1] = json(v[i], seen) end
    else
      for k,x in pairs(v) do
        if type(k) == 'string' and type(x) ~= 'function' then
          a[#a+1] = json(k)..':'..json(x, seen)
        end
      end
    end
    seen[v] = nil
    return (n > 0 and '[' or '{')..table.concat(a, ',')..(n > 0 and ']' or '}')
  end
  local function emit(kind, extra)
    if not control[1] or not scr or not scr.ip then return end
    local ip = scr.ip
    local ev = extra or {}
    ev.type, ev.file, ev.block, ev.count = kind, ip.file, ip.block, ip.count
    ev.visit = state.visit
    ev.stack = {}
    for _,v in ipairs(scr.gss or {}) do
      ev.stack[#ev.stack+1] = {v[1], v[2], (v[3] or 0)+1}
    end
    ev.language = get_language and get_language() or 'ja'
    ev.variables = {}
    for k,v in pairs(f or {}) do
      if type(v) == 'number' or type(v) == 'string' or type(v) == 'boolean' then
        ev.variables[k] = v
      end
    end
    ev.names = {}
    if getHeroName then
      for _,k in ipairs({'ln','fn'}) do
        local ok,v = pcall(getHeroName,k)
        if ok then ev.names[k] = v end
      end
    end
    out('\30RENPYLENS'..json(ev))
  end
  local wrapped = rawget(G, '__renpylens_wrapped') or {}
  for name,fn in pairs(wrapped) do
    if G[name] == fn then G[name] = state.originals[name] end
  end
  wrapped = {}
  G.__renpylens_wrapped = wrapped
  local originals, disable = {}, nil
  state.originals = originals
  local function observe(fn, ...)
    local ok,err = pcall(fn, ...)
    if not ok and state.last_error ~= err then
      state.last_error = err
      out('\30RENPYLENS'..json({type='bridge_error', message=tostring(err)}))
    end
  end
  local function wrap(name, before, after)
    local old = G[name]
    if type(old) == 'function' and wrapped[name] ~= old then
      local fn = function(...)
        if not control[1] then
          disable()
          return old(...)
        end
        if before then observe(before, ...) end
        local function pack(...) return {n=select('#', ...), ...} end
        local result = pack(old(...))
        if control[1] and after then observe(after, ...) end
        return unpack(result, 1, result.n)
      end
      originals[name] = old
      G[name], wrapped[name] = fn, fn
    end
  end
  local function text(parts)
    local result = {}
    for _,v in ipairs(parts or {}) do
      if type(v) == 'string' then result[#result+1] = v
      elseif type(v) == 'table' then
        if v[1] == 'heroname' then result[#result+1] = heroname(v, true) or ''
        elseif v[1] == 'rt' or v[1] == 'rt2' or v[1] == 'br' then result[#result+1] = '\n' end
      end
    end
    return table.concat(result)
  end
  local function dialogue(p)
    local ip = scr.ip
    state.last_display = table.concat({ip.file or '', ip.block or '', ip.count or 0}, ':')
    state.visit = state.visit + 1
    emit('dialogue', {text=text(getTextBlockFloat(p)), speaker=getNameChar(p)})
  end
  wrap('mw_advtext', function(p)
    dialogue(p)
  end)
  local function menu()
    local bl = ast and scr and scr.ip and ast[scr.ip.block]
    local choices = bl and bl.select and bl.select[get_language()]
    if choices then
      state.visit = state.visit + 1
      local visible = {}
      for i,v in ipairs(scr.select or {}) do
        if not (v.disable and init.game_selcond_hide == 'on') then
          visible[#visible+1] = {index=i-1, text=choices[i], disabled=v.disable}
        end
      end
      emit('choices', {choices=visible})
    end
  end
  wrap('select_view', nil, menu)
  wrap('select_clicknext', function()
    emit('menu_selected', {choice_index=(scr.select.id or 0)-1})
  end)
  local function reset()
    state.last_display = nil
    emit('position_reset')
  end
  wrap('readScript', reset)
  wrap('readScriptStart', reset)
  wrap('restore', reset)
  wrap('quickjump', reset)
  local function snapshot()
    if not scr or not scr.ip or not ast or not ast[scr.ip.block] or not getTextBlock then return end
    local p = getTextBlock(scr.ip.block)
    if scr.select and #scr.select > 0 then
      menu()
    elseif p and (p[get_language()] or p.ja) then
      local ip = scr.ip
      local position = table.concat({ip.file or '', ip.block or '', ip.count or 0}, ':')
      if state.last_display ~= position then dialogue(p) end
    end
  end
  wrap('mw_redraw', reset, snapshot)
  G.__renpylens_snapshot = snapshot
  disable = function()
    control[1] = false
    for name,fn in pairs(wrapped) do
      if G[name] == fn then G[name] = originals[name] end
    end
    if G.__renpylens_wrapped == wrapped then G.__renpylens_wrapped = {} end
  end
  G.__renpylens_disable = disable
  -- state.control roots this boolean array in _G until the next installation.
end
