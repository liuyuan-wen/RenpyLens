# RENPYLENS_MANAGED_FILE: godot-bridge
extends Node
## External Godot 4 observer. All SceneTree and ResourceLoader work stays on the main thread.

var _session = ""
var _port = 0
var _graph = ""
var _seq = 0
var _version = 0
var _elapsed = 0.0
var _display_dirty = true
var _retry_at = 0
var _wire = StreamPeerTCP.new()
var _connected = false
var _outbox: Array = []
var _pending = PackedByteArray()
var _control = TCPServer.new()
var _clients: Array = []
var _controls: Dictionary = {}
var _managers: Dictionary = {}
var _candidates: Dictionary = {}
var _resources: Dictionary = {}
var _manager_resources: Dictionary = {}
var _lookahead = 10
var _presentation = 0
var _last_signature = ""
var _last_font_signature = ""
var _last_identity = ""
var _locale = ""
var _runtime_ready = false
var _startup_error = ""
var _stopping = false
var _scan: Dictionary = {}
var _variables = RegEx.new()
var _bbcode = RegEx.new()
var _images = RegEx.new()
var _embedded = false
var _embedded_units: Dictionary = {}
var _embedded_serial = 0
var _embedded_version = 0
var _embedded_signature = ""
var _embedded_tags = RegEx.new()
var _embedded_fonts: Dictionary = {}
var _embedded_font_files: Dictionary = {}
var _embedded_popup_sizes: Dictionary = {}
var _embedded_labels: Dictionary = {}
var _font_adaptation = false
var _font_observations: Dictionary = {}
var _source_fonts: Dictionary = {}
var _font_jobs: Array = []


func _ready():
	process_mode = Node.PROCESS_MODE_ALWAYS
	var config_path = get_script().resource_path.get_base_dir().path_join("session.json")
	var settings = JSON.parse_string(FileAccess.get_file_as_string(config_path))
	if not settings is Dictionary or not settings.has("session_id") or not settings.has("port"):
		push_error("RenpyLens: missing Godot session configuration: " + config_path)
		queue_free()
		return
	_session = str(settings.session_id)
	_port = int(settings.port)
	_lookahead = clampi(int(settings.get("prefetch_count", 10)), 0, 200)
	_graph = "godot:%s:%s" % [OS.get_process_id(), Time.get_ticks_usec()]
	_locale = TranslationServer.get_locale()
	_variables.compile("\\{\\{[^{}]+\\}\\}")
	_bbcode.compile("\\[/?(?:b|i|u|s|code|center|left|right|fill|indent|color|bgcolor|fgcolor|font|font_size|outline_size|outline_color|url|wave|tornado|shake|fade|rainbow|pulse|table|cell|ul|ol|li|p|dropcap|opentype_features)(?:[= ][^\\]]*)?\\]")
	_images.compile("\\[img[^\\]]*\\].*?\\[/img\\]")
	_embedded_tags.compile("\\[[^\\]]*\\]")
	var error = _control.listen(_port + 1, "127.0.0.1")
	if error != OK:
		push_error("RenpyLens: cannot listen on Godot control port %s (error %s)" % [_port + 1, error])
		# Text transport still reports the cause instead of leaving the host waiting.
		_startup_error = "Godot control port %s is busy." % (_port + 1)
		set_process(true)
		return
	get_tree().node_added.connect(_register_node)
	get_tree().node_removed.connect(_remove_node)
	_register_tree(get_tree().root)
	RenderingServer.frame_pre_draw.connect(_capture_display)
	call_deferred("_finish_startup")


func _finish_startup():
	await get_tree().process_frame
	if not _stopping:
		_runtime_ready = true
		if _connected:
			_emit("runtime_ready")
			_emit("presentation_ready", {"actual_mode":"embedded" if _embedded else "overlay"})


func _process(delta):
	if _stopping:
		return
	_network_tick()
	_control_tick()
	_font_resource_tick()
	_elapsed += delta
	if _elapsed >= 0.1 and _runtime_ready:
		_elapsed = 0.0
		var locale = TranslationServer.get_locale()
		if _locale != locale:
			_locale = locale
			_last_signature = ""
			_restore_embedded()
		_poll_text()
		if _embedded:
			_embedded_snapshot()
		_display_dirty = false


func _mark_display_dirty():
	_display_dirty = true


func _capture_display():
	if _stopping or not _runtime_ready or not _display_dirty:
		return
	# CanvasItem redraws cover text, typewriter and visibility changes. Coalesce
	# them at the render boundary; the slow poll still covers non-CanvasItem UI.
	_display_dirty = false
	_poll_text()
	if _embedded:
		_embedded_snapshot()
	_flush_outbox()


func _packet(kind, data = {}):
	_seq += 1
	var packet = {"type": kind, "engine": "godot", "protocol_version": 3,
		"session_id": _session, "graph_id": _graph, "event_seq": _seq,
		"state_version": _version, "pid": OS.get_process_id()}
	packet.merge(data, true)
	return packet


func _emit(kind, data = {}):
	if _connected:
		_outbox.append(_packet(kind, data))


func _send_ready():
	if not _startup_error.is_empty():
		_emit("bridge_error", {"message": _startup_error})
		return
	_emit("hook_ready", {"control_port": _port + 1, "prefetch_control": true})
	if _runtime_ready:
		_emit("runtime_ready")
		_emit("presentation_ready", {"actual_mode":"embedded" if _embedded else "overlay"})


func _network_tick():
	_wire.poll()
	var status = _wire.get_status()
	if status == StreamPeerTCP.STATUS_CONNECTED:
		if not _connected:
			_connected = true
			_last_signature = ""
			# Ready precedes text even after the desktop host has restarted.
			_send_ready()
		_flush_outbox()
	elif status != StreamPeerTCP.STATUS_CONNECTING:
		if _connected:
			_connected = false
			_restore_embedded()
			_embedded = false
			_outbox.clear()
			_pending.clear()
			_font_jobs.clear()
			if not _scan.is_empty():
				_scan.cancelled = true
		if Time.get_ticks_msec() >= _retry_at:
			_retry_at = Time.get_ticks_msec() + 1000
			_wire.disconnect_from_host()
			_wire.connect_to_host("127.0.0.1", _port)


func _flush_outbox():
	if not _connected:
		return
	if _pending.is_empty():
		for packet in _outbox:
			_pending.append_array(JSON.stringify(packet).to_utf8_buffer())
			_pending.append(0)
		_outbox.clear()
	if not _pending.is_empty():
		var sent = _wire.put_partial_data(_pending)
		if sent[0] == OK:
			_pending = _pending.slice(int(sent[1]))
		else:
			_wire.disconnect_from_host()


func _control_tick():
	while _control.is_connection_available():
		_clients.append({"peer": _control.take_connection(), "data": PackedByteArray(), "started": Time.get_ticks_msec()})
	for client in _clients.duplicate():
		var peer = client.peer
		peer.poll()
		var count = peer.get_available_bytes() if peer.get_status() == StreamPeerTCP.STATUS_CONNECTED else 0
		if count > 0:
			var received = peer.get_partial_data(count)
			if received[0] == OK:
				client.data.append_array(received[1])
		if client.data.size() > 32 * 1024 * 1024 or Time.get_ticks_msec() - client.started > 5000:
			peer.disconnect_from_host()
			_clients.erase(client)
		elif peer.get_status() != StreamPeerTCP.STATUS_CONNECTED:
			var command = JSON.parse_string(client.data.get_string_from_utf8())
			_clients.erase(client)
			if command is Dictionary and str(command.get("session_id", "")) == _session:
				_command(command)


func _command(command):
	match command.get("command", ""):
		"scan_all":
			var job_id = str(command.get("job_id", ""))
			if job_id.is_empty():
				return
			if not _scan.is_empty():
				_emit("bulk_scan_error", {"job_id": job_id, "message": "A Godot text scan is already running."})
				return
			_scan = {"job_id": job_id, "locale": TranslationServer.get_locale(), "cancelled": false,
				"seen": {}, "items": [], "collect_characters": command.get("collect_characters", false),
				"character_keys": {}, "characters": []}
			call_deferred("_scan_all", _scan)
		"cancel_scan":
			if not _scan.is_empty() and command.get("job_id") == _scan.job_id:
				_scan.cancelled = true
		"shutdown":
			_stop()
		"presentation":
			_embedded_command(command)
		"font_configure":
			_font_adaptation = bool(command.get("enabled", false))
			if not _font_adaptation:
				_font_jobs.clear()
				_font_observations.clear()
				_source_fonts.clear()
			_mark_display_dirty()
		"font_resources":
			if _font_adaptation:
				for identity in command.get("ids", []):
					if _source_fonts.has(identity) and not _font_jobs.any(func(job): return job.id == identity):
						_font_jobs.append({"id":identity,"offset":0})
		"set_prefetch_count":
			var count = clampi(int(command.get("lookahead_limit", command.get("count", _lookahead))), 0, 200)
			if count != _lookahead:
				_lookahead = count
				_last_signature = ""


func _register_tree(node):
	_register_node(node)
	for child in node.get_children():
		_register_tree(child)


func _register_node(node):
	if node == self or is_ancestor_of(node):
		return
	if node is Label or node is RichTextLabel or node is Button or node is PopupMenu or node is ItemList or node is TabBar or node is Tree or node is Label3D:
		_controls[node.get_instance_id()] = weakref(node)
		_mark_display_dirty()
		if node is CanvasItem and not node.draw.is_connected(_mark_display_dirty):
			node.draw.connect(_mark_display_dirty)
			node.visibility_changed.connect(_mark_display_dirty)
			if node is Control:
				node.resized.connect(_mark_display_dirty)
	# The interface belongs to Dialogue Manager, not a particular Autoload name.
	if node.has_signal("got_dialogue") and node.has_signal("dialogue_started") and node.has_method("get_next_dialogue_line") and node.has_method("translate"):
		var id = node.get_instance_id()
		if not _managers.has(id):
			_managers[id] = weakref(node)
			node.connect("got_dialogue", _got_dialogue.bind(id))
			node.connect("dialogue_started", _dialogue_started.bind(id))
			if node.has_signal("dialogue_ended"):
				node.connect("dialogue_ended", _dialogue_ended.bind(id))


func _remove_node(node):
	var id = node.get_instance_id()
	_controls.erase(id)
	_mark_display_dirty()
	_managers.erase(id)
	_candidates.erase(id)
	_manager_resources.erase(id)


func _dialogue_started(resource, manager_id):
	_candidates.erase(manager_id)
	if resource is Resource:
		_remember_resource(resource)
		_manager_resources[manager_id] = resource


func _dialogue_ended(_resource, manager_id):
	_candidates.erase(manager_id)


func _properties(object):
	var names = {}
	for property in object.get_property_list():
		names[str(property.name)] = true
	return names


func _remember_resource(resource):
	var properties = _properties(resource)
	if not properties.has("lines") or not properties.has("first_title"):
		return false
	if not resource.get("lines") is Dictionary:
		return false
	var path = str(resource.resource_path)
	_resources[path] = resource
	if not path.is_empty():
		var uid = ResourceLoader.get_resource_uid(path)
		if uid != ResourceUID.INVALID_ID:
			_resources[ResourceUID.id_to_text(uid)] = resource
			_resources[ResourceUID.id_to_text(uid).trim_prefix("uid://")] = resource
	return true


func _line_location(id, manager_id):
	var resource = _manager_resources.get(manager_id)
	var line_id = str(id)
	if "@" in line_id:
		var parts = line_id.split("@", true, 1)
		line_id = parts[1]
		resource = _resources.get(parts[0], resource)
	return {"resource": resource, "line_id": line_id.split("|", true, 1)[0]}


func _template_for(id, manager_id):
	var location = _line_location(id, manager_id)
	var resource = location.resource
	var line_id = location.line_id
	if resource != null and resource.get("lines").has(line_id):
		return resource.get("lines")[line_id]
	return {}


func _got_dialogue(line, manager_id):
	if line == null:
		return
	var props = _properties(line)
	if not props.has("text") or not props.has("id"):
		return
	_presentation += 1
	var template = _template_for(line.get("id"), manager_id)
	var location = _line_location(line.get("id"), manager_id)
	var candidate = {"id": str(line.get("id")), "text": _plain(str(line.get("text"))),
		"who": str(TranslationServer.translate(str(line.get("character")))) if props.has("character") else "",
		"character_id": str(line.get("character")) if props.has("character") else "",
		"template": _localized_dialogue(template, manager_id), "responses": [], "visit": _presentation,
		"resource_path": location.resource.resource_path if location.resource != null else "", "line_id": location.line_id,
		"next_id": str(line.get("next_id")) if props.has("next_id") else "", "manager_id": manager_id}
	if props.has("responses") and line.get("responses") is Array:
		for response in line.get("responses"):
			var response_template = _template_for(response.get("id"), manager_id)
			var response_location = _line_location(response.get("id"), manager_id)
			candidate.responses.append({"id": str(response.get("id")), "text": _plain(str(response.get("text"))),
				"template": _localized_dialogue(response_template, manager_id),
				"resource_path": response_location.resource.resource_path if response_location.resource != null else "",
				"line_id": response_location.line_id})
	# Parsing can run ahead of the visible balloon. Keep the displayed candidate
	# until a newer parsed line is actually shown by a control.
	var candidates = _candidates.get(manager_id, [])
	candidates.append(candidate)
	if candidates.size() > 16:
		candidates.pop_front()
	_candidates[manager_id] = candidates


func _static_prefetch_line(data, manager_id):
	if not data is Dictionary or data.get("type") != "dialogue":
		return {}
	# Dialogue Manager can cache a previously evaluated destination in next_id.
	if data.has("next_id_expression"):
		return {}
	for key in ["condition", "siblings", "concurrent_lines", "responses", "text_replacements", "character_replacements", "inline_mutations"]:
		if data.get(key):
			return {}
	# Newer compiler formats use a different translation-key policy. The
	# observed text remains available even when lookahead cannot prove it.
	if data.has("static_id") and not TranslationServer.get_loaded_locales().is_empty():
		return {}
	var source = _plain(_localized_dialogue(data, manager_id))
	var character = str(data.get("character", ""))
	if source.is_empty() or "{{" in source or "[" in source or "{{" in character or "[[" in character:
		return {}
	return {"source": source, "display_text": source, "character_id": character,
		"who": str(TranslationServer.translate(character)) if not character.is_empty() else ""}


func _prefetch_line_id(value, resource):
	var id = str(value)
	if "|" in id:
		return ""
	if "@" not in id:
		return id
	var parts = id.split("@")
	if parts.size() != 2 or parts[0].is_empty():
		return ""
	if _resources.get(parts[0]) == resource:
		return parts[1]
	var uid = ResourceUID.text_to_id("uid://" + parts[0])
	if not ResourceUID.has_id(uid) or ResourceUID.get_id_path(uid) != resource.resource_path:
		return ""
	return parts[1]


func _dialogue_prefetch(candidate):
	if _lookahead <= 0 or candidate.resource_path.is_empty() or not candidate.responses.is_empty():
		return []
	var resource = _resources.get(candidate.resource_path)
	if resource == null or _prefetch_line_id(candidate.id, resource) != candidate.line_id:
		return []
	var lines = resource.get("lines")
	if not lines is Dictionary:
		return []
	var anchor = lines.get(candidate.line_id, {})
	var observed = _static_prefetch_line(anchor, candidate.manager_id)
	if observed.is_empty() or observed.source != candidate.text or observed.character_id != candidate.character_id:
		return []
	var id = _prefetch_line_id(candidate.next_id, resource)
	if id != _prefetch_line_id(anchor.get("next_id", ""), resource):
		return []
	var visited = {candidate.line_id: true}
	var rows: Array = []
	while rows.size() < _lookahead and not id.is_empty() and not visited.has(id):
		var data = lines.get(id, {})
		var row = _static_prefetch_line(data, candidate.manager_id)
		if row.is_empty():
			break
		row.location = {"resource": candidate.resource_path, "line": id}
		rows.append(row)
		visited[id] = true
		id = _prefetch_line_id(data.get("next_id", ""), resource)
	return rows


func _localized_dialogue(data, manager_id = 0):
	if data.is_empty() or not data.has("text"):
		return ""
	var source = str(data.text)
	var key = str(data.get("translation_key", source))
	var manager_ref = _managers.get(manager_id)
	var manager = manager_ref.get_ref() if manager_ref != null else null
	# Read the plugin's mode, but never call a game-supplied translation/resolve method.
	var mode = int(manager.get("translation_source")) if manager != null and _properties(manager).has("translation_source") else 1
	if TranslationServer.get_loaded_locales().is_empty() or mode == 0:
		return source
	if key.is_empty() or key == source:
		return str(TranslationServer.translate(source))
	if mode == 2:
		return str(TranslationServer.translate(key))
	if mode == 3:
		return str(TranslationServer.translate(source, key))
	var files = ProjectSettings.get_setting("internationalization/locale/translations", [])
	for file in files:
		if str(file).get_extension() in ["po", "mo"]:
			return str(TranslationServer.translate(source, key))
	return str(TranslationServer.translate(key))


func _plain(text):
	return _bbcode.sub(_images.sub(text, "", true), "", true).replace("[br]", "\n").replace("[lb]", "[").replace("[rb]", "]").strip_edges()


func _escape_regex(text):
	var result = ""
	for character in text:
		if character in "\\.^$|?*+()[]{}":
			result += "\\"
		result += character
	return result


func _canonical(text, bbcode = true):
	var value = _plain(text) if bbcode else text.strip_edges()
	var result = ""
	var offset = 0
	var index = 0
	for found in _variables.search_all(value):
		result += value.substr(offset, found.get_start() - offset) + "⟦RL_VAR_%s⟧" % index
		offset = found.get_end()
		index += 1
	return result + value.substr(offset)


func _segment(template, display):
	var value = _plain(template)
	var result = {"source": display, "display_text": display, "token_values": {}}
	var matches = _variables.search_all(value)
	if matches.is_empty():
		return result
	var pattern = "^"
	var offset = 0
	var literal_size = 0
	for found in matches:
		var literal = value.substr(offset, found.get_start() - offset)
		if offset > 0 and literal.is_empty():
			return result
		literal_size += literal.length()
		pattern += _escape_regex(literal) + "(.*?)"
		offset = found.get_end()
	var suffix = value.substr(offset)
	literal_size += suffix.length()
	if literal_size == 0:
		return result
	pattern += _escape_regex(suffix) + "$"
	var regex = RegEx.new()
	regex.compile(pattern)
	var resolved = regex.search(display)
	if resolved == null:
		return result
	var greedy = RegEx.new()
	greedy.compile(pattern.replace("(.*?)", "(.*)"))
	var other = greedy.search(display)
	for index in range(matches.size()):
		if resolved.get_string(index + 1) != other.get_string(index + 1):
			return result
		result.token_values["⟦RL_VAR_%s⟧" % index] = resolved.get_string(index + 1)
	result.source = _canonical(value)
	return result


func _canvas_rect(node):
	return node.get_global_transform_with_canvas() * Rect2(Vector2.ZERO, node.size)


func _visible(node):
	if node is Label3D:
		return node.is_visible_in_tree() and node.modulate.a > 0
	if node is Window:
		return node.visible and node.size.x > 0 and node.size.y > 0
	if not node.is_visible_in_tree() or node.modulate.a == 0 or node.self_modulate.a == 0:
		return false
	if (node is Label or node is RichTextLabel) and node.visible_characters == 0:
		return false
	var rectangle = _canvas_rect(node)
	if not rectangle.has_area() or not rectangle.intersects(node.get_viewport_rect()):
		return false
	var parent = node.get_parent()
	while parent != null:
		if parent is CanvasItem and parent.modulate.a == 0:
			return false
		if parent is Control and parent.clip_contents:
			rectangle = rectangle.intersection(_canvas_rect(parent))
			if not rectangle.has_area():
				return false
		parent = parent.get_parent()
	return true


func _control_text(node):
	if not (node is Label or node is RichTextLabel or node is Button or node is Label3D):
		return ""
	var saved = _embedded_units.get(str(node.get_instance_id()) + ":text", {})
	if not saved.is_empty() and str(node.text) == saved.get("applied", ""):
		return saved.source
	if node is RichTextLabel:
		return node.get_parsed_text().strip_edges()
	var text = str(node.text)
	if node is Label3D:
		return str(node.tr(text)).strip_edges()
	var automatic = node.can_auto_translate() if node.has_method("can_auto_translate") else bool(node.get("auto_translate"))
	if automatic:
		text = node.tr(text)
	return text.strip_edges()


func _embedded_raw(slot):
	var node = slot.reference.get_ref()
	if node == null:
		return null
	if slot.kind == "text":
		return str(node.text)
	if slot.kind == "tree":
		var item = slot.item.get_ref()
		return item.get_text(slot.index) if item != null else null
	if slot.kind == "tab":
		return node.get_tab_title(slot.index) if slot.index < node.tab_count else null
	return node.get_item_text(slot.index) if slot.index < node.item_count else null


func _embedded_write(slot, value):
	var node = slot.reference.get_ref()
	if slot.kind == "text":
		# Godot preserves visible_ratio when text changes, which can round a
		# partly revealed shorter translation down to zero visible characters.
		var characters = node.visible_characters if node is Label or node is RichTextLabel else -1
		node.text = value
		if node is Label or node is RichTextLabel:
			node.visible_characters = characters
		if node is Label and value == slot.get("applied", null) and _embedded_labels.has(node.get_instance_id()):
			_embedded_label_constrain(node, _embedded_labels[node.get_instance_id()])
	elif slot.kind == "tree":
		var item = slot.item.get_ref()
		if item != null:
			item.set_text(slot.index, value)
	elif slot.kind == "tab":
		node.set_tab_title(slot.index, value)
	else:
		node.set_item_text(slot.index, value)
	if node is CanvasItem:
		node.queue_redraw()


func _embedded_font_current(node, key):
	return node.get_theme_font(key) if node is Control or node is Window else (node.font if node.font != null else ThemeDB.fallback_font)


func _embedded_font_source(node, key):
	var id = node.get_instance_id()
	var current = _embedded_font_current(node, key)
	var saved = _embedded_fonts.get(id, {}).get(key, {})
	if not saved.is_empty() and current == saved.applied:
		return saved.original if saved.original != null else ThemeDB.fallback_font
	return current


func _embedded_font_observation(font):
	var family = font.get_font_name()
	var style = font.get_font_style_name()
	var reference = {"id":"godot:" + JSON.stringify([family,style]),"family":family,"style":style}
	if not _font_adaptation:
		return reference
	var face = font.variation_face_index if font is FontVariation else 0
	var base = font
	while base is FontVariation and base.base_font != null:
		base = base.base_font
	if not base is FontFile:
		return reference
	var key = "%s:%s" % [base.get_instance_id(),face]
	if not _font_observations.has(key):
		var data = base.get_data()
		if data.is_empty() or data.size() > 128 * 1024 * 1024:
			_font_observations[key] = ""
		else:
			var hash = HashingContext.new()
			hash.start(HashingContext.HASH_SHA256)
			hash.update(data)
			var identity = "godot:font:" + hash.finish().hex_encode() + ":" + str(face)
			_font_observations[key] = identity
			_source_fonts[identity] = {"font":weakref(base),"face":face}
	var identity = _font_observations[key]
	if not identity.is_empty():
		reference.id = identity
		reference.resource = true
	return reference


func _font_resource_tick():
	if _font_jobs.is_empty() or not _connected or not _pending.is_empty():
		return
	var job = _font_jobs[0]
	var source = _source_fonts.get(job.id, {})
	var font = source.font.get_ref() if not source.is_empty() else null
	if font == null:
		_font_jobs.pop_front()
		return
	var data = font.get_data()
	var end = mini(job.offset + 256 * 1024,data.size())
	_emit("font_resource", {"id":job.id,"face":source.face,"offset":job.offset,
		"total":data.size(),"data":Marshalls.raw_to_base64(data.slice(job.offset,end))})
	job.offset = end
	if end == data.size():
		_font_jobs.pop_front()


func _embedded_typography(node):
	var font = _embedded_font_source(node, "normal_font" if node is RichTextLabel else "font")
	if node is Label:
		var label = _embedded_labels.get(node.get_instance_id(), {})
		var settings = label.get("settings") if node.label_settings == label.get("applied_settings") else node.label_settings
		if settings != null and settings.font != null:
			font = settings.font
	var reference = _embedded_font_observation(font)
	return {"font":reference} if not reference.family.is_empty() else {}


func _embedded_label_save(node):
	if not node is Label:
		return
	var id = node.get_instance_id()
	if not _embedded_labels.has(id):
		_embedded_labels[id] = {"reference":weakref(node), "settings":node.label_settings,
			"override":node.has_theme_font_size_override("font_size"), "font_size":node.get_theme_font_size("font_size"),
			"minimum":node.custom_minimum_size, "height":node.size.y, "signature":""}


func _embedded_label_restore(id):
	var saved = _embedded_labels.get(id, {})
	if saved.is_empty():
		return
	var node = saved.reference.get_ref()
	if node != null:
		if saved.has("applied_settings") and node.label_settings == saved.applied_settings:
			node.label_settings = saved.settings
		elif saved.has("applied_size") and node.get_theme_font_size("font_size") == saved.applied_size:
			if saved.override:
				node.add_theme_font_size_override("font_size", saved.font_size)
			else:
				node.remove_theme_font_size_override("font_size")
		if saved.has("applied_minimum") and node.custom_minimum_size == saved.applied_minimum:
			node.custom_minimum_size = saved.minimum
	_embedded_labels.erase(id)


func _embedded_label_bounds(node, saved):
	var bounds = node.size
	var container = node.get_parent() is Container
	if container:
		bounds.y = saved.height
	# A non-wrapping Label naturally grows to its text's minimum width. Its
	# original short string is not a layout limit; use the actual clip region.
	var transform = node.get_global_transform_with_canvas().affine_inverse()
	var visible = transform * node.get_viewport_rect()
	var parent = node.get_parent()
	while parent != null:
		if parent is Control and parent.clip_contents:
			visible = visible.intersection(transform * _canvas_rect(parent))
		parent = parent.get_parent()
	if node.autowrap_mode == TextServer.AUTOWRAP_OFF and not node.clip_text and not container:
		bounds.x = maxf(0, visible.end.x)
	else:
		bounds.x = minf(bounds.x, visible.end.x)
	bounds.y = minf(bounds.y, visible.end.y)
	return bounds


func _embedded_fit_label(node, text):
	if not node is Label:
		return
	_embedded_label_save(node)
	var saved = _embedded_labels[node.get_instance_id()]
	if node.label_settings != saved.get("applied_settings", saved.settings):
		saved.settings = node.label_settings
		saved.erase("applied_settings")
	if node.label_settings == null and node.get_theme_font_size("font_size") != saved.get("applied_size", saved.font_size):
		saved.font_size = node.get_theme_font_size("font_size")
		saved.override = node.has_theme_font_size_override("font_size")
	var settings = saved.settings
	var size = settings.font_size if settings != null else saved.font_size
	var font = saved.get("translated_font", settings.font if settings != null and settings.font != null else node.get_theme_font("font"))
	var bounds = _embedded_label_bounds(node, saved)
	var style = node.get_theme_stylebox("normal")
	var signature = [text, bounds, size, font.get_instance_id(), style.get_instance_id(), style.get_minimum_size(), style.get_offset(),
		node.autowrap_mode, node.language, node.text_direction, node.uppercase, node.get_theme_constant("line_spacing")]
	if str(signature) == saved.signature:
		_embedded_label_constrain(node, saved)
		return
	saved.signature = str(signature)
	# A separate native Label shapes the entire text using the same font,
	# wrapping and margins. Its hidden parent is this observer, outside the
	# game's containers; entering the tree initializes Godot's native theme cache.
	var measure = Label.new()
	measure.hide()
	measure.text = text
	measure.autowrap_mode = node.autowrap_mode
	measure.language = node.language
	measure.text_direction = node.text_direction
	measure.uppercase = node.uppercase
	measure.justification_flags = node.justification_flags
	measure.layout_direction = Control.LAYOUT_DIRECTION_RTL if node.is_layout_rtl() else Control.LAYOUT_DIRECTION_LTR
	measure.add_theme_font_override("font", font)
	measure.add_theme_stylebox_override("normal", style)
	measure.add_theme_constant_override("line_spacing", node.get_theme_constant("line_spacing"))
	if settings != null:
		measure.label_settings = settings.duplicate()
		measure.label_settings.font = font
	add_child(measure)
	var low = 1
	var high = size
	var fitted = 1
	while low <= high:
		var candidate = (low + high) / 2
		if measure.label_settings != null:
			measure.label_settings.font_size = candidate
		else:
			measure.add_theme_font_size_override("font_size", candidate)
		measure.size = Vector2(bounds.x, 0)
		var required = measure.get_minimum_size()
		if required.x <= bounds.x and required.y <= bounds.y:
			fitted = candidate
			low = candidate + 1
		else:
			high = candidate - 1
	measure.free()
	if node.get_parent() is Container:
		# A smaller glyph size must not pull following images up, just as a
		# longer translation must not push them out of their original slots.
		saved.applied_minimum = Vector2(saved.minimum.x, maxf(saved.minimum.y, saved.height))
		node.custom_minimum_size = saved.applied_minimum
	if settings != null:
		var replacement = settings.duplicate()
		replacement.font = font
		replacement.font_size = fitted
		saved.applied_settings = replacement
		node.label_settings = replacement
	else:
		saved.applied_size = fitted
		node.add_theme_font_size_override("font_size", fitted)
	_embedded_label_constrain(node, saved)


func _embedded_label_constrain(node, saved):
	# A size requested while the old larger glyphs were present may have been
	# clamped to that old minimum. Apply the actual clip/layout limit again now
	# so centered/right-aligned text uses the available rectangle too.
	var bounds = _embedded_label_bounds(node, saved)
	node.size = Vector2(minf(node.size.x, bounds.x), minf(node.size.y, bounds.y))


func _embedded_font_restore(id):
	for font in _embedded_fonts.get(id, {}).values():
		var node = font.reference.get_ref()
		if node == null or _embedded_font_current(node, font.key) != font.applied:
			continue
		if node is Control or node is Window:
			if font.override:
				node.add_theme_font_override(font.key, font.original)
			else:
				node.remove_theme_font_override(font.key)
		else:
			node.font = font.original
	_embedded_fonts.erase(id)
	if _embedded_popup_sizes.has(id):
		var saved = _embedded_popup_sizes[id]
		var popup = saved.reference.get_ref()
		if popup != null:
			popup.size = saved.size
		_embedded_popup_sizes.erase(id)


func _embedded_apply_fonts(node, translated, fallbacks, adapted):
	var id = node.get_instance_id()
	_embedded_font_restore(id)
	var label = _embedded_labels.get(id, {})
	if not label.is_empty():
		label.erase("translated_font")
	var settings = label.get("settings") if node is Label and node.label_settings == label.get("applied_settings") else (node.label_settings if node is Label else null)
	var uses_label_font = settings != null and settings.font != null
	if fallbacks.is_empty():
		return
	if node is PopupMenu and not _embedded_popup_sizes.has(id):
		_embedded_popup_sizes[id] = {"reference":weakref(node), "size":node.size}
	var saved = _embedded_fonts.get(id, {})
	var keys = ["normal_font", "bold_font", "italics_font", "bold_italics_font", "mono_font"] if node is RichTextLabel else (["font", "font_separator"] if node is PopupMenu else ["font"])
	for key in keys:
		var current = settings.font if uses_label_font else _embedded_font_current(node, key)
		var styled = adapted and key in ["font", "normal_font"]
		var missing = false
		for character in _plain(translated):
			if not current.has_char(character.unicode_at(0)):
				missing = true
				break
		if not missing and not styled:
			continue
		var replacement = current.duplicate()
		var fonts = current.fallbacks.duplicate()
		for index in fallbacks.size():
			var descriptor = fallbacks[index]
			var identity = str(descriptor.path) + ":" + str(descriptor.face)
			if not _embedded_font_files.has(identity):
				var file = FontFile.new()
				if file.load_dynamic_font(str(descriptor.path)) != OK:
					continue
				var variation = FontVariation.new()
				variation.base_font = file
				variation.variation_face_index = int(descriptor.face)
				_embedded_font_files[identity] = variation
			var loaded = _embedded_font_files[identity]
			if styled and index == 0:
				replacement = loaded.duplicate()
				fonts.push_front(current)
			else:
				fonts.append(loaded)
		replacement.fallbacks = fonts
		if uses_label_font:
			label.translated_font = replacement
			continue
		var old = saved.get(key, {})
		if old.is_empty() or current != old.applied:
			old = {"reference":weakref(node), "key":key,
				"override":node.has_theme_font_override(key) if node is Control or node is Window else true,
				"original":current if node is Control or node is Window else node.font}
		old.applied = replacement
		saved[key] = old
		if node is Control or node is Window:
			node.add_theme_font_override(key, replacement)
		else:
			node.font = replacement
	_embedded_fonts[id] = saved


func _restore_embedded():
	for slot in _embedded_units.values():
		if slot.has("applied") and _embedded_raw(slot) == slot.applied:
			_embedded_write(slot, slot.raw)
	_embedded_units.clear()
	for id in _embedded_labels.keys():
		_embedded_label_restore(id)
	for id in _embedded_fonts.keys():
		_embedded_font_restore(id)
	_embedded_font_files.clear()
	_embedded_signature = ""


func _embedded_snapshot():
	var found = {}
	var units: Array = []
	for reference in _controls.values():
		var node = reference.get_ref()
		if node == null or not _visible(node):
			continue
		var slots: Array = []
		if node is Label or node is RichTextLabel or node is Button or node is Label3D:
			slots.append({"kind":"text", "index":0})
		if node is PopupMenu or node is ItemList or node is OptionButton:
			for index in node.item_count:
				slots.append({"kind":"item", "index":index})
		if node is TabBar:
			for index in node.tab_count:
				slots.append({"kind":"tab", "index":index})
		if node is Tree:
			var item = node.get_root()
			while item != null:
				for index in node.columns:
					if not item.is_editable(index) and node.get_item_area_rect(item, index).intersects(Rect2(Vector2.ZERO,node.size)):
						slots.append({"kind":"tree", "index":index, "item":weakref(item)})
				item = item.get_next_visible()
		for slot in slots:
			var key = "%s:%s%s" % [node.get_instance_id(), slot.kind, "" if slot.kind == "text" else str(slot.index)]
			if slot.kind == "tree":
				key += ":" + str(slot.item.get_ref().get_instance_id())
			slot.reference = reference
			var raw = _embedded_raw(slot)
			if raw == null:
				continue
			var old = _embedded_units.get(key, {})
			if not old.is_empty() and old.reference.get_ref() == node and (raw == old.raw or raw == old.get("applied", null)):
				slot = old
			else:
				_embedded_label_restore(node.get_instance_id())
				_embedded_serial += 1
				slot.raw = raw
				slot.source = _control_text(node) if slot.kind == "text" else node.tr(raw).strip_edges()
				slot.revision = _embedded_serial
			if slot.source.is_empty():
				continue
			found[key] = slot
			if slot.has("applied") and raw == slot.applied:
				_embedded_fit_label(node, slot.applied)
			var typography = _embedded_typography(node)
			if slot.get("typography", {}) != typography:
				_embedded_serial += 1
				slot.revision = _embedded_serial
				slot.typography = typography
			units.append({"id":key, "source":slot.source, "revision":slot.revision, "typography":typography})
	# Hidden controls still need restoration when the user returns to overlay.
	for key in _embedded_units:
		if not found.has(key):
			var slot = _embedded_units[key]
			if slot.has("applied") and _embedded_raw(slot) == slot.applied:
				_embedded_write(slot, slot.raw)
	_embedded_units = found
	var visible_nodes = {}
	for slot in found.values():
		visible_nodes[slot.reference.get_ref().get_instance_id()] = true
	for id in _embedded_fonts.keys():
		if not visible_nodes.has(id):
			_embedded_font_restore(id)
	for id in _embedded_labels.keys():
		if not visible_nodes.has(id):
			_embedded_label_restore(id)
	var signature = JSON.stringify(units)
	if signature != _embedded_signature:
		_embedded_signature = signature
		_embedded_version += 1
		_emit("presentation_snapshot", {"version":_embedded_version, "units":units})


func _embedded_rich(raw, translated):
	var result = ""
	var end = 0
	var consumed = 0
	var position = 0
	var length = _embedded_tags.sub(raw, "", true).length()
	for tag in _embedded_tags.search_all(raw):
		consumed += tag.get_start() - end
		var upto = int(translated.length() * consumed / maxi(1, length))
		result += translated.substr(position, upto - position) + tag.get_string()
		position = upto
		end = tag.get_end()
	return result + translated.substr(position)


func _embedded_command(command):
	var failure = ""
	match command.get("action", ""):
		"mode":
			_embedded = command.get("mode") == "embedded"
			if not _embedded:
				_restore_embedded()
			_embedded_signature = ""
			_embedded_snapshot()
		"snapshot":
			# Logical detach can leave this TCP connection alive. Re-establish
			# availability before freshly reading the actual visible controls;
			# preserve page identity while bypassing only capture deduplication.
			_send_ready()
			if _runtime_ready and _startup_error.is_empty():
				_last_signature = ""
				_poll_text()
				_embedded_signature = ""
				_embedded_snapshot()
		"clear":
			_restore_embedded()
			_embedded_snapshot()
		"apply":
			if _embedded:
				for unit in command.units:
					var slot = _embedded_units.get(unit.id, {})
					if slot.is_empty() or slot.source != unit.source or slot.revision != unit.revision:
						continue
					var raw = _embedded_raw(slot)
					if raw == slot.raw or raw == slot.get("applied", null):
						var node = slot.reference.get_ref()
						_embedded_label_save(node)
						_embedded_apply_fonts(node, str(unit.translation), unit.get("fallback_fonts", []), unit.get("font_adapted", false))
						slot.applied = _embedded_rich(slot.raw, unit.translation) if node is RichTextLabel and node.bbcode_enabled else str(unit.translation)
						_embedded_fit_label(node, slot.applied)
						_embedded_write(slot, slot.applied)
		_:
			failure = "Unknown presentation command"
	_emit("presentation_result", {"request_id":command.request_id, "error":failure, "mode":"embedded" if _embedded else "overlay"})


func _button(node):
	var parent = node
	while parent != null:
		if parent is BaseButton:
			return parent
		parent = parent.get_parent()
	return null


func _poll_text():
	var visible: Array = []
	for reference in _controls.values():
		var node = reference.get_ref()
		if node != null and _visible(node):
			var text = _control_text(node)
			if not text.is_empty():
				visible.append({"node": node, "text": text, "position": _canvas_rect(node).position})
	visible.sort_custom(func(a, b):
		return a.position.y < b.position.y if not is_equal_approx(a.position.y, b.position.y) else a.position.x < b.position.x)
	var selected = {}
	for candidates in _candidates.values():
		for candidate in candidates:
			for item in visible:
				if item.text == candidate.text and (selected.is_empty() or candidate.visit > selected.visit):
					selected = candidate
	var current = {}
	var choices: Array = []
	var identity = ""
	var screen = selected.is_empty()
	if not selected.is_empty():
		current = _segment(selected.template, selected.text)
		current.merge({"who": selected.who, "character_id": selected.character_id, "node_id": selected.id,
			"resource_path": selected.resource_path, "line_id": selected.line_id})
		var matching = visible.filter(func(item): return item.text == selected.text)
		if matching.size() == 1:
			current.typography = _embedded_typography(matching[0].node)
		identity = "%s:%s" % [selected.id, selected.visit]
		var choice_seen = {}
		for item in visible:
			if _button(item.node) == null:
				continue
			for response in selected.responses:
				if response.text == item.text and not choice_seen.has(response.id):
					var segment = _segment(response.template, response.text)
					segment.node_id = response.id
					segment.resource_path = response.resource_path
					segment.line_id = response.line_id
					segment.typography = _embedded_typography(item.node)
					choices.append(segment)
					choice_seen[response.id] = true
	else:
		var texts: Array = []
		var seen = {}
		for item in visible:
			if not seen.has(item.text):
				texts.append(item.text)
				seen[item.text] = true
		var text = "\n".join(texts)
		current = {"source": text, "display_text": text, "screen_text": true}
		identity = "screen:" + text
	var fonts = [current.get("typography", {})]
	current.erase("typography")
	for choice in choices:
		fonts.append(choice.get("typography", {}))
		choice.erase("typography")
	var signature = JSON.stringify([_locale, identity, current, choices])
	if not fonts[0].is_empty():
		current.typography = fonts[0]
	for index in choices.size():
		if not fonts[index + 1].is_empty():
			choices[index].typography = fonts[index + 1]
	var font_signature = JSON.stringify(fonts)
	if signature == _last_signature:
		if font_signature != _last_font_signature:
			_last_font_signature = font_signature
			_emit("font_update", {"node_id":current.get("node_id", identity),
				"what":current.get("display_text", ""), "who":current.get("who", ""),
				"current_segment":current,"choice_segments":choices})
		return
	_last_signature = signature
	_last_font_signature = font_signature
	if identity != _last_identity:
		_last_identity = identity
		_version += 1
	_emit("current", {"current_segment": current, "choice_segments": choices,
		"screen_text": screen, "menu_active": not choices.is_empty(), "node_id": current.get("node_id", identity),
		"prefetch": [] if screen or not choices.is_empty() else _dialogue_prefetch(selected),
		"history_position": {"visit": identity + ":" + str(_version)},
		"location": {"resource": current.get("resource_path", ""), "line": current.get("line_id", "")} })


func _scan_check(job):
	return not _stopping and not job.cancelled and TranslationServer.get_locale() == job.locale


func _paths(job):
	var paths: Array = []
	var folders: Array = ["res://"]
	var seen = {}
	while not folders.is_empty() and _scan_check(job):
		var folder = str(folders.pop_back())
		var directory = DirAccess.open(folder)
		if directory == null:
			continue
		for child in directory.get_directories():
			if not child.begins_with("."):
				folders.append(folder.path_join(child))
		for file in directory.get_files():
			var path = folder.path_join(file)
			if path.ends_with(".remap"):
				path = path.trim_suffix(".remap")
			if path.get_extension() in ["dialogue", "tres", "res", "tscn", "scn"] and not seen.has(path):
				paths.append(path)
				seen[path] = true
		await get_tree().process_frame
	paths.sort()
	return paths


func _scan_add(job, source, kind = "dialogue", speaker = "", bbcode = true, character_id = "", metadata = {}):
	var text = _canonical(source, bbcode)
	if text.is_empty() or job.seen.has(text):
		return
	job.seen[text] = true
	var row = {"source": text, "entry_type": kind, "speaker": speaker, "character_id": character_id}
	row.merge(metadata)
	job.items.append(row)
	if job.items.size() >= 200:
		_flush_scan(job)


func _flush_scan(job):
	if not job.items.is_empty() or not job.characters.is_empty():
		var chunk = {"job_id": job.job_id, "items": job.items.duplicate()}
		if not job.characters.is_empty():
			chunk["characters"] = job.characters.duplicate()
		_emit("bulk_scan_chunk", chunk)
		job.items.clear()
		job.characters.clear()


func _scan_dialogue(job, resource):
	var manager_id = int(_managers.keys()[0]) if not _managers.is_empty() else 0
	var lines = resource.get("lines")
	var count = 0
	for line_id in lines:
		var line = lines[line_id]
		if not _scan_check(job):
			return
		if line is Dictionary and line.get("type") in ["dialogue", "response"] and line.has("text"):
			var raw_character = line.get("character", "")
			var character = str(raw_character)
			var speaker = str(TranslationServer.translate(character)) if not character.is_empty() else ""
			# Name discovery is independent of the workbench's existing body-text identity.
			if job.collect_characters and line.type == "dialogue" and not line.get("character_replacements") \
					and (raw_character is String or raw_character is StringName):
				if not character.strip_edges().is_empty() and not job.character_keys.has(character) \
						and not "{{" in character and not "[[" in character and not "{{" in speaker and not "[[" in speaker:
					job.character_keys[character] = true
					job.characters.append({"character_id": character, "who": speaker})
					if job.characters.size() >= 200:
						_flush_scan(job)
			_scan_add(job, _localized_dialogue(line, manager_id), "choice" if line.type == "response" else "dialogue",
				speaker, true, character,
				{"resource_path": resource.resource_path, "line_id": str(line_id)})
		count += 1
		if count % 200 == 0:
			await get_tree().process_frame


func _scan_scene(job, packed):
	var state = packed.get_state()
	var automatic_nodes = {}
	for index in range(state.get_node_count()):
		if not _scan_check(job):
			return
		var type = str(state.get_node_type(index))
		var node_path = str(state.get_node_path(index))
		var text = ""
		var automatic = automatic_nodes.get(node_path.get_base_dir(), true)
		var bbcode = false
		for property in range(state.get_node_property_count(index)):
			var name = str(state.get_node_property_name(index, property))
			var value = state.get_node_property_value(index, property)
			if name == "text":
				text = str(value)
			elif name == "auto_translate_mode":
				if int(value) != 0:
					automatic = int(value) == 1
			elif name == "auto_translate":
				automatic = bool(value)
			elif name == "bbcode_enabled":
				bbcode = bool(value)
		automatic_nodes[node_path] = automatic
		if index == 0:
			automatic_nodes[""] = automatic
		if index % 200 == 0:
			await get_tree().process_frame
		if not (ClassDB.is_parent_class(type, "Label") or ClassDB.is_parent_class(type, "RichTextLabel") or ClassDB.is_parent_class(type, "Button")):
			continue
		if automatic:
			text = str(TranslationServer.translate(text))
		_scan_add(job, text, "dialogue", "", bbcode)


func _scan_translations(job):
	var locales = [str(job.locale), str(ProjectSettings.get_setting("internationalization/locale/fallback", "en"))]
	var files = ProjectSettings.get_setting("internationalization/locale/translations", [])
	for path in files:
		if not _scan_check(job):
			return
		var resource = ResourceLoader.load(str(path))
		if not resource is Translation:
			continue
		var relevant = false
		for locale in locales:
			if TranslationServer.compare_locales(locale, resource.get_locale()) > 0:
				relevant = true
		if not relevant:
			continue
		var count = 0
		if resource is OptimizedTranslation:
			# Optimized exports retain values but deliberately discard source keys.
			for text in resource.get_translated_message_list():
				if not _scan_check(job):
					return
				_scan_add(job, str(text))
				count += 1
				if count % 200 == 0:
					await get_tree().process_frame
		else:
			for entry in resource.get_message_list():
				if not _scan_check(job):
					return
				var parts = str(entry).split(char(4), true, 1)
				var context = parts[0] if parts.size() == 2 else ""
				var source = parts[1] if parts.size() == 2 else parts[0]
				_scan_add(job, str(TranslationServer.translate(source, context)))
				count += 1
				if count % 200 == 0:
					await get_tree().process_frame
		await get_tree().process_frame


func _scan_all(job):
	var paths = await _paths(job)
	# Dialogue metadata wins when the same text also appears in a language catalog.
	var scenes: Array = []
	for path in paths:
		if not _scan_check(job):
			break
		if path.get_extension() in ["tscn", "scn"]:
			scenes.append(path)
		else:
			var resource = ResourceLoader.load(path)
			if resource is PackedScene:
				scenes.append(path)
			elif resource != null and _remember_resource(resource):
				await _scan_dialogue(job, resource)
		await get_tree().process_frame
	for path in scenes:
		if not _scan_check(job):
			break
		var scene = ResourceLoader.load(path)
		if scene is PackedScene:
			await _scan_scene(job, scene)
		await get_tree().process_frame
	if _scan_check(job):
		await _scan_translations(job)
	if not _stopping:
		if job.cancelled:
			_emit("bulk_scan_cancelled", {"job_id": job.job_id})
		elif TranslationServer.get_locale() != job.locale:
			_emit("bulk_scan_error", {"job_id": job.job_id, "message": "The game language changed during scanning. Scan again."})
		else:
			_flush_scan(job)
			_emit("bulk_scan_finished", {"job_id": job.job_id, "count": job.seen.size(), "locale": job.locale})
	_scan = {}


func _stop():
	_restore_embedded()
	_stopping = true
	if not _scan.is_empty():
		_scan.cancelled = true
	_control.stop()
	_wire.disconnect_from_host()
	for client in _clients:
		client.peer.disconnect_from_host()
	_clients.clear()
	_controls.clear()
	_candidates.clear()
	_resources.clear()
	_manager_resources.clear()
	queue_free()


func _exit_tree():
	_restore_embedded()
	_stopping = true
	_control.stop()
	_wire.disconnect_from_host()
	for client in _clients:
		client.peer.disconnect_from_host()
	_controls.clear()
	_candidates.clear()
	_resources.clear()
	_manager_resources.clear()
