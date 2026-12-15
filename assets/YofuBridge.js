// The entry module calls these hooks in the original YOFU renderer sandbox.
const __rlYofu = (() => {
    const original = Symbol('RenpyLens original');
    const dialogueCommands = new Set(['text', 'text_when', 'warning']);
    const mediaCommands = new Set(['portrait', 'cast', 'cast_update', 'cast_clear', 'bg',
        'bgm', 'play_bgm', 'bgm_stop', 'stop_bgm', 'bgs', 'play_bgs', 'bgs_stop', 'stop_bgs', 'se', 'play_se',
        'video_pause', 'video_resume']);
    const config = __rlYofuConfig;
    let services, store, cursor, page, dialogue;
    let ready = '', enabled = false, lookahead = 0, serial = 0, barrier = 0;
    let outbox = [], sending = false;
    const prepared = new Map();
    const fontResources = new Map();
    let fontSerial = 0;
    const originalFonts = new Map();
    const visibleFonts = new Set();
    const slotFonts = new Map();
    const fontRetries = new Map();
    let fontFrame = 0;
    let sourceFontFrame = 0;
    const raw = value => value?.[original] ?? value;
    const text = value => typeof value === 'string' ? value.trim() : '';
    const nativeLanguage = () => services.i18n.lang === 'ja';
    const snapshotKey = 'renpylens-yofu-' + config.port;
    const address = config.port && `http://127.0.0.1:${config.port}/${config.token}`;

    function refreshLayout() {
        if (fontFrame) return;
        fontFrame = requestAnimationFrame(() => {
            fontFrame = 0;
            window.dispatchEvent(new Event('renpylens-yofu-font'));
        });
    }

    function availableRanges(exclude) {
        const points = [...new Set(Array.from(exclude, char => char.codePointAt(0)))].sort((a, b) => a - b);
        let start = 0;
        const ranges = [];
        for (const end of [...points, 0x110000]) {
            if (start < end) ranges.push(`U+${start.toString(16)}-${(end - 1).toString(16)}`);
            start = end + 1;
        }
        return ranges.join(',');
    }

    const fontIdentity = row => JSON.stringify([row.resource, row.exclude]);

    function selectedFont(identity) {
        for (const plan of slotFonts.values()) {
            const row = plan.find(candidate => candidate.resource && fontIdentity(candidate) === identity);
            if (row) return row;
        }
    }

    function scheduleFontRetry(identity, resource) {
        if (fontRetries.has(identity) || !selectedFont(identity)) return;
        const timer = setTimeout(() => {
            fontRetries.delete(identity);
            const row = selectedFont(identity);
            if (row && fontResources.get(identity) === resource) rendererFamily(row);
        }, Math.max(0, resource.retryAt - Date.now()));
        fontRetries.set(identity, timer);
    }

    function rendererFamily(row) {
        if (!row.resource) return row.family;
        const identity = fontIdentity(row);
        const resource = fontResources.get(identity);
        if (resource?.state === 'ready') return resource.alias;
        if (resource?.state === 'pending') return;
        if (resource?.state === 'failed' && Date.now() < resource.retryAt) {
            scheduleFontRetry(identity, resource);
            return;
        }
        const delay = Math.min((resource?.delay || 250) * 2, 8000);
        fontResources.set(identity, {state:'pending'});
        void loadFont(identity, row, delay);
    }

    async function loadFont(identity, row, delay) {
        const alias = `RenpyLens YOFU ${++fontSerial}`;
        let face;
        try {
            const options = {display:'swap'};
            if (row.exclude) options.unicodeRange = availableRanges(row.exclude);
            face = new FontFace(alias, `url("${address}/fonts/${row.resource}")`, options);
            await face.load();
            document.fonts.add(face);
        } catch {
            const failure = {state:'failed', delay, retryAt:Date.now() + delay};
            fontResources.set(identity, failure);
            if (face) document.fonts.delete(face);
            scheduleFontRetry(identity, failure);
            return;
        }
        fontResources.set(identity, {state:'ready', alias});
        for (const [slot, plan] of slotFonts) {
            if (plan.some(candidate => candidate.resource === row.resource && candidate.exclude === row.exclude)) {
                applyFont(slot, plan);
                refreshLayout();
            }
        }
    }

    function setFont(slot, plan = []) {
        if (plan.length) slotFonts.set(slot, plan);
        else slotFonts.delete(slot);
        for (const [identity, timer] of fontRetries) {
            if (!selectedFont(identity)) {
                clearTimeout(timer);
                fontRetries.delete(identity);
            }
        }
        applyFont(slot, plan);
    }

    function applyFont(slot, plan) {
        const style = document.documentElement.style;
        const name = '--rl-yofu-' + slot;
        const families = Array.from(new Set(plan.map(rendererFamily).filter(Boolean)));
        if (families.length) {
            const value = families.map(family => JSON.stringify(family)).join(', ') + ',';
            if (style.getPropertyValue(name) === value) return;
            style.setProperty(name, value);
            visibleFonts.add(slot);
        } else {
            if (!visibleFonts.delete(slot)) return;
            style.removeProperty(name);
        }
        if (slot === 'dialogue') refreshLayout();
    }

    function clearFonts(choicesOnly = false) {
        for (const slot of slotFonts.keys()) {
            if (!choicesOnly || slot.startsWith('choice-')) setFont(slot);
        }
    }

    function withSource(value, source) {
        if (address) value[original] = raw(source);
        return value;
    }

    function originalLine(value, speakerPattern) {
        if (!address) return null;
        // Localized strings without a source object have no safe original ID.
        if (!nativeLanguage() && !value?.[original]) return null;
        const source = raw(value);
        const body = typeof source === 'string' ? source : source?.text;
        if (typeof body !== 'string') return null;
        const match = speakerPattern.exec(body);
        return match ? {who:match[1], source:match[2].startsWith('「') ? match[2].slice(1, -1) : match[2]}
                     : {who:'', source:body};
    }

    function stamp() {
        // Language switching reloads the renderer while the host stays connected.
        sessionStorage.setItem(snapshotKey + '-serial', String(++serial));
        return serial;
    }

    function storyRow(who, source, wid, label) {
        source = text(source);
        who = text(who);
        if (!source) return null;
        const location = {label, wid:wid || [who, source]};
        return {source, who, display_text:source, location, node_id:'yofu/' + JSON.stringify(location)};
    }

    function commandRow(command, label) {
        command = raw(command);
        return storyRow(command.name, command.text, command.wid, label);
    }

    function capturedLine(speaker, body, options) {
        const label = services.dsl.label || '';
        if (options && Object.hasOwn(options, '__rlSource')) {
            const line = options.__rlSource;
            return line && storyRow(line.who, line.source, options.wid, label);
        }
        const command = cursor?.commands[cursor.index];
        if (dialogueCommands.has(command?.cmd) && command.wid === options?.wid) {
            return commandRow(command, label);
        }
        return nativeLanguage() ? storyRow(speaker, body, options?.wid, label) : null;
    }

    function key(row) {
        return JSON.stringify([row.node_id, row.source]);
    }

    function nextRows(item) {
        const position = item.cursor;
        if (!item.row || !position || !dialogueCommands.has(position.commands[position.index]?.cmd)) return [];
        const current = commandRow(position.commands[position.index], position.label);
        if (!current || key(current) !== key(item.row)) return [];
        const result = [];
        for (let i = position.index + 1; i < position.commands.length && result.length < lookahead; i++) {
            const command = position.commands[i];
            // Conditions, choices and other commands can change the route or text.
            if (mediaCommands.has(command.cmd)) continue;
            if (command.cmd !== 'text') break;
            const row = commandRow(command, position.label);
            if (!row) break;
            result.push(row);
        }
        return result;
    }

    function emit(event) {
        if (!ready) return;
        if (outbox.length === 256) outbox.shift();
        outbox.push(event);
        if (!sending) void flush();
    }

    async function flush() {
        sending = true;
        try {
            while (outbox.length) {
                const epoch = ready;
                const events = outbox.splice(0, 16);
                const response = await fetch(address, {
                    method:'POST', headers:{'Content-Type':'application/json'},
                    body:JSON.stringify({epoch, events}), signal:AbortSignal.timeout(5000),
                });
                if (!response.ok || !(await response.json()).accepted) throw new Error('YOFU event rejected');
            }
        } catch {
            disconnect();
        } finally {
            sending = false;
        }
    }

    function snapshot() {
        emit({type:'presentation_snapshot', version:stamp(), units:page?.units ?? [],
              page_captured:!!(page?.row || page?.choices?.length),
              page_writable:!page || page.writable, overlay_required:!!page && !page.writable});
    }

    function originalTypography(slot) {
        const native = originalFonts.get(slot) || '';
        const match = /^\s*(?:"([^"]+)"|'([^']+)'|([^,]+))/.exec(native);
        const family = (match?.[1] || match?.[2] || match?.[3] || '').trim();
        if (!family) return {};
        const generic = !match[1] && !match[2] && /^(serif|sans-serif|cursive|fantasy)$/i.test(family);
        return {font:{id:generic ? 'css:'+family.toLowerCase() : 'yofu:'+family, family}};
    }

    const typographySlot = (role, index) => role === 'choice' ? 'choice-'+index : role;

    function scheduleFontSnapshot() {
        if (sourceFontFrame) return;
        sourceFontFrame = requestAnimationFrame(() => {
            sourceFontFrame = 0;
            if (!page?.open || !ready) return;
            let changed = false;
            page.units = page.units.map(unit => {
                const typography = originalTypography(typographySlot(unit.role,unit.index));
                if (typography.font?.id === unit.typography?.font?.id) return unit;
                changed = true;
                return {...unit, typography, revision:stamp()};
            });
            if (changed) {
                const {row, menu, revision} = page;
                const node = row?.node_id || menu || '';
                if (node) emit({type:'font_update',event_seq:stamp(),state_version:revision,node_id:node,
                    what:row?.display_text || '',who:row?.who || '',...pageTypography()});
                snapshot();
            }
        });
    }

    function pageTypography() {
        const {row, choices} = page;
        return {current_segment:row ? {...row, typography:{
                    ...originalTypography('dialogue'),speaker_font:originalTypography('speaker').font}} : {source:''},
                choice_segments:(choices || []).map(option => ({...option,
                    typography:originalTypography('choice-'+option.choice_index)}))};
    }

    function report() {
        if (!page) return;
        const {row, choices, revision} = page;
        const node = row?.node_id || page.menu || '';
        if (node) {
            emit({type:'current', event_seq:stamp(), state_version:revision, node_id:node,
                  location:row?.location, history_position:{visit:String(revision)},
                  ...pageTypography(),
                  menu_active:!!choices, prefetch:row ? nextRows(page) : []});
        } else {
            emit({type:'route_invalidated',reason:'page-source-unavailable',event_seq:stamp(),state_version:revision});
        }
        snapshot();
    }

    function setPage(value) {
        const revision = stamp();
        const unit = (role, source, index, binding) => ({role, source, index, binding,
            typography:originalTypography(typographySlot(role,index)),
            id:`${revision}/${role}/${index}`, revision, state_version:revision});
        const units = [];
        if (value.row && value.writable) {
            const {node_id, source, who} = value.row;
            units.push(unit('dialogue', source, 0, {node_id}));
            if (who) units.push(unit('speaker', who, 0));
        }
        for (const option of value.choices || []) {
            units.push(unit('choice', option.source, option.choice_index,
                            {menu_id:value.menu, choice_index:option.choice_index}));
        }
        page = {...value, revision, units, open:true};
        report();
    }

    function restore() {
        clearFonts();
        if (!page) return;
        const change = {};
        if (dialogue) Object.assign(change, {text:dialogue.body, speaker:dialogue.speaker});
        if (page.options && store.getState().choices) change.choices = page.options;
        store.setState(change);
    }

    function disconnect() {
        if (enabled) restore();
        enabled = false;
        ready = '';
        barrier = 0;
        outbox = [];
        prepared.clear();
    }

    function handle(message) {
        if (message.command !== 'presentation') return;
        const accepted = [];
        const order = message.render_order || 0;
        const acknowledge = () => emit({type:'presentation_result', request_id:message.request_id,
            mode:enabled ? 'embedded' : 'overlay', applied_unit_ids:accepted});
        if (order && order < barrier) return acknowledge();
        if (message.action === 'mode') {
            barrier = order || barrier;
            enabled = message.mode === 'embedded';
            sessionStorage.setItem(snapshotKey + '-mode', enabled ? ready : '');
            if (!enabled) {
                prepared.clear();
                restore();
            }
            snapshot();
        } else if (message.action === 'clear') {
            barrier = order || barrier;
            prepared.clear();
            restore();
            if (page) {
                const revision = stamp();
                page.units = page.units.map(unit => ({...unit, revision}));
            }
            snapshot();
        } else if (message.action === 'snapshot') {
            snapshot();
        } else if (message.action === 'invalidate_ui') {
            prepared.clear();
        } else if (enabled && page?.open && message.action === 'prepare' && message.state_version === page.revision) {
            const route = [page.row, ...nextRows(page)].filter(Boolean).map(key);
            prepared.clear();
            for (const row of message.units || []) {
                if (route.includes(key(row)) && row.translation) {
                    row.fallback_fonts?.forEach(rendererFamily);
                    row.speaker?.fallback_fonts?.forEach(rendererFamily);
                    prepared.set(key(row), row);
                }
            }
        } else if (enabled && page?.open && message.action === 'apply') {
            const change = {};
            for (const row of message.units || []) {
                const unit = page.units.find(unit => unit.id === row.id && unit.revision === row.revision && unit.source === row.source);
                if (!unit || !text(row.translation)) continue;
                const slot = unit.role === 'choice' ? `choice-${unit.index}` : unit.role;
                setFont(slot, row.fallback_fonts);
                if (unit.role === 'dialogue') change.text = row.translation;
                if (unit.role === 'speaker') change.speaker = row.translation;
                if (unit.role === 'choice' && store.getState().choices) {
                    change.choices ||= [...store.getState().choices];
                    change.choices[unit.index] = {...change.choices[unit.index], text:row.translation};
                }
                accepted.push(unit.id);
            }
            if (accepted.length) store.setState(change);
        }
        acknowledge();
    }

    async function listen() {
        let retry = 120;
        while (true) {
            try {
                const response = await fetch(address, {signal:AbortSignal.timeout(3500), cache:'no-store'});
                if (!response.ok) throw new Error('YOFU bridge disconnected');
                const {epoch, controls, lookahead:limit} = await response.json();
                const count = Number.isSafeInteger(limit) && limit > 0 ? limit : 0;
                const changed = lookahead !== count;
                lookahead = count;
                if (ready !== epoch) {
                    disconnect();
                    ready = epoch;
                    enabled = sessionStorage.getItem(snapshotKey + '-mode') === epoch;
                    emit({type:'hook_ready'});
                    emit({type:'runtime_ready'});
                    emit({type:'presentation_ready', prepared_pages:true,can_capture:true,can_write:true,
                          actual_mode:enabled ? 'embedded' : 'overlay',overlay_required:true});
                    for (const control of controls) handle(control);
                    report();
                } else {
                    for (const control of controls) handle(control);
                    if (changed && page?.open && page.row) {
                        const future = nextRows(page);
                        const allowed = new Set(future.map(key));
                        for (const identity of prepared.keys()) {
                            if (!allowed.has(identity)) prepared.delete(identity);
                        }
                        emit({type:'prefetch', event_seq:stamp(), state_version:page.revision,
                              node_id:page.row.node_id, prefetch:future});
                    }
                }
                retry = 120;
            } catch {
                disconnect();
                await new Promise(resolve => setTimeout(resolve, retry));
                retry = Math.min(retry * 2, 1000);
            }
        }
    }

    function bind(runtime, box) {
        if (!address) return;
        services = runtime;
        store = box;
        serial = Number(sessionStorage.getItem(snapshotKey + '-serial')) || 0;
        const {show, showNoWait, showChoices, advance, pick, reset} = box.getState();
        const wrap = native => (speaker, body, options) => {
            const row = capturedLine(speaker, body, options);
            const previous = page?.cursor;
            const following = previous && cursor && previous.commands === cursor.commands &&
                previous.generation === cursor.generation && previous.index < cursor.index &&
                cursor.commands.slice(previous.index + 1, cursor.index).every(command => mediaCommands.has(command.cmd));
            const writable = !!row && (!!options?.wid || !!options?.__rlSource ||
                dialogueCommands.has(cursor?.commands[cursor.index]?.cmd));
            const cached = enabled && writable && following ? prepared.get(key(row)) : null;
            if (!following) prepared.clear();
            clearFonts(true);
            setFont('dialogue', cached?.fallback_fonts);
            setFont('speaker', cached?.speaker?.fallback_fonts);
            dialogue = {speaker, body};
            const result = native(cached?.speaker?.translation || speaker, cached?.translation || body, options);
            setPage({row, cursor, writable});
            return result;
        };
        box.setState({
            show:wrap(show), showNoWait:wrap(showNoWait),
            showChoices(options, meta) {
                const command = cursor?.commands[cursor.index];
                const sourceOptions = command?.cmd === 'choice' ? raw(command).choices : null;
                const choices = options.flatMap((option, index) => {
                    const base = sourceOptions?.[index] || option[original];
                    const source = text(base?.text ?? (base ? `選択肢${index + 1}` : nativeLanguage() ? option.text : ''));
                    return source ? [{source, display_text:source, choice_index:index}] : [];
                });
                const id = meta?.wid || choices.map(option => option.source);
                const menu = choices.length ? 'yofu-menu/' + JSON.stringify([services.dsl.label, id]) : '';
                prepared.clear();
                clearFonts(true);
                const result = showChoices(options, meta);
                setPage({menu, choices, options, writable:choices.length > 0 && choices.length === options.length});
                return result;
            },
            advance() {
                if (page && store.getState().waiting) page.open = false;
                return advance();
            },
            pick(selected) {
                if (page?.open && page.menu) {
                    const index = page.options.findIndex(option => option.goto === selected);
                    const choice = page.choices.find(option => option.choice_index === index);
                    if (choice) emit({type:'menu_selected', event_seq:stamp(), state_version:page.revision,
                        node_id:page.menu, choice_index:index, choice_segment:choice});
                    page.open = false;
                    clearFonts(true);
                }
                return pick(selected);
            },
            reset() {
                const hadPage = !!page;
                page = dialogue = cursor = null;
                prepared.clear();
                clearFonts();
                if (hadPage) {
                    const revision = stamp();
                    emit({type:'route_invalidated', reason:'reset', event_seq:revision, state_version:revision});
                    snapshot();
                }
                return reset();
            },
        });
        void listen();
    }

    return {bind, withSource, originalLine, font(slot, native) {
        if (typeof native === 'string' && originalFonts.get(slot) !== native) {
            originalFonts.set(slot,native);
            scheduleFontSnapshot();
        }
        return address ? `var(--rl-yofu-${slot},) ${native}` : native;
    }, step(engine, commands, index) {
        if (services?.dsl === engine) cursor = {commands, index, label:engine.label, generation:engine.gen};
    }};
})();
