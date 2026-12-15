# RENPYLENS_MANAGED_FILE: godot-bridge
extends Node
## Godot 3.5 lacks Godot 4's TextServer and dialogue resources. Keep the
## same host envelopes and restrict writeback to proven native properties.

var session = ""
var graph = ""
var port = 0
var wire = StreamPeerTCP.new()
var control = TCP_Server.new()
var clients = []
var connected = false
var retry_at = 0
var pending = PoolByteArray()
var sequence = 0
var state_version = 0
var presentation_version = 0
var revision = 0
var embedded = false
var controls = {}
var slots = {}
var text_signature = null
var display_signature = null
var elapsed = 0.0
var markup = RegEx.new()
var startup_error = ""


func _ready():
	pause_mode = Node.PAUSE_MODE_PROCESS
	var config = File.new()
	var path = get_script().resource_path.get_base_dir().plus_file("session.json")
	if config.open(path, File.READ) != OK:
		queue_free()
		return
	var decoded = JSON.parse(config.get_as_text())
	if decoded.error != OK or not decoded.result is Dictionary:
		queue_free()
		return
	session = str(decoded.result.get("session_id", ""))
	port = int(decoded.result.get("port", 0))
	if session.empty() or port < 1 or port > 65534:
		push_error("RenpyLens: could not initialize the Godot 3 control channel")
		queue_free()
		return
	graph = "godot:%s:%s" % [OS.get_process_id(), OS.get_ticks_usec()]
	var error = control.listen(port + 1, "127.0.0.1")
	if error != OK:
		startup_error = "Godot 3 control port %s is busy (error %s)." % [port + 1, error]
		push_error("RenpyLens: " + startup_error)
		return
	markup.compile("\\[/?(?:b|i|u|s|center|left|right)\\]")
	get_tree().connect("node_added", self, "register")
	get_tree().connect("node_removed", self, "unregister")
	register_tree(get_tree().root)


func register_tree(node):
	register(node)
	for child in node.get_children():
		register_tree(child)


func register(node):
	if (node is Label or node is RichTextLabel or node is Button) and not node.has_meta("renpylens_display"):
		controls[str(node.get_instance_id())] = weakref(node)


func unregister(node):
	var key = str(node.get_instance_id())
	if slots.has(key):
		restore(slots[key])
		slots.erase(key)
	controls.erase(key)


func emit(kind, fields = {}):
	if not connected:
		return
	sequence += 1
	var packet = {"type":kind, "engine":"godot", "protocol_version":3, "pid":OS.get_process_id(),
		"session_id":session, "graph_id":graph, "event_seq":sequence, "state_version":state_version}
	for key in fields:
		packet[key] = fields[key]
	pending.append_array(JSON.print(packet).to_utf8())
	pending.append(0)


func handshake():
	if not startup_error.empty():
		emit("bridge_error", {"message":startup_error})
		return
	emit("hook_ready", {"control_port": port + 1})
	emit("runtime_ready")
	emit("presentation_ready", {"overlay_required": true, "actual_mode":"embedded" if embedded else "overlay"})


func _process(delta):
	var status = wire.get_status()
	if status == StreamPeerTCP.STATUS_CONNECTED:
		if not connected:
			connected = true
			text_signature = null
			display_signature = null
			handshake()
		if startup_error.empty():
			receive_controls()
			elapsed += delta
			if elapsed >= 0.1:
				elapsed = 0.0
				snapshot()
		if not pending.empty():
			var sent = wire.put_partial_data(pending)
			if sent[0] != OK:
				wire.disconnect_from_host()
			elif sent[1] > 0:
				pending = pending.subarray(sent[1], pending.size() - 1) if sent[1] < pending.size() else PoolByteArray()
	elif status != StreamPeerTCP.STATUS_CONNECTING:
		if connected:
			connected = false
			embedded = false
			clear()
			pending = PoolByteArray()
		if OS.get_ticks_msec() >= retry_at:
			retry_at = OS.get_ticks_msec() + 1000
			wire.disconnect_from_host()
			wire.connect_to_host("127.0.0.1", port)


func receive_controls():
	while control.is_connection_available():
		clients.append({"peer":control.take_connection(), "data":PoolByteArray(), "started":OS.get_ticks_msec()})
	for client in clients.duplicate():
		var available = client.peer.get_available_bytes()
		if available > 0 and available <= 32 * 1024 * 1024 - client.data.size():
			var read = client.peer.get_partial_data(available)
			if read[0] == OK:
				var data = client.data
				data.append_array(read[1])
				client.data = data
			var decoded = JSON.parse(client.data.get_string_from_utf8())
			if decoded.error == OK:
				client.peer.disconnect_from_host()
				clients.erase(client)
				if decoded.result is Dictionary and decoded.result.get("session_id") == session:
					command(decoded.result)
		elif OS.get_ticks_msec() - client.started > 5000 or not client.peer.is_connected_to_host():
			client.peer.disconnect_from_host()
			clients.erase(client)


func raw(node):
	if node is RichTextLabel:
		# 3.5 exposes BBCode source separately from text appended at runtime.
		return [node.bbcode_text, node.text] if node.bbcode_enabled else [null, node.text]
	return [null, node.text]


func writable(node, value):
	if node is Label:
		return node.visible_characters < 0 and node.lines_skipped == 0
	if node is Button:
		return node.icon == null
	if not node is RichTextLabel:
		return true
	if value[0] == null or value[0].empty() or node.selection_enabled or node.visible_characters >= 0:
		return false
	if node.get_content_height() > node.rect_size.y:
		return false
	var plain = markup.sub(value[0], "", true)
	return plain == value[1] and plain.find("[") < 0 and plain.find("]") < 0


func snapshot():
	var texts = []
	var units = []
	var seen = {}
	var visible = {}
	var fallback = false
	var keys = controls.keys()
	keys.sort()
	for key in keys:
		var reference = controls[key]
		var node = reference.get_ref()
		if node == null or not node.is_visible_in_tree() or not node.get_global_rect().intersects(node.get_viewport_rect()):
			continue
		var value = raw(node)
		var slot = slots.get(key, {})
		if slot.empty() or (slot.raw != value and slot.get("applied") != value):
			if not slot.empty():
				restore(slot)
			revision += 1
			slot = {"reference":reference, "revision":revision, "raw":value,
				"source":node.tr(value[1]).strip_edges(), "fonts":{}}
		var source = slot.source
		if source.empty():
			continue
		if not seen.has(source):
			seen[source] = true
			texts.append(source)
		if not writable(node, slot.raw):
			fallback = true
			continue
		visible[key] = slot
		var unit = {"id":key, "source":source, "revision":slot.revision, "role":"interface"}
		if node is Button:
			unit.purpose = "button_label"
			unit.context_key = str(node.get_path())
		units.append(unit)
	for key in slots:
		if not visible.has(key):
			restore(slots[key])
	slots = visible
	var signature = PoolStringArray(texts).join("\n")
	if signature != text_signature:
		if text_signature != null:
			state_version += 1
		text_signature = signature
		emit("current", {"node_id":"screen:" + str(state_version), "screen_text":true,"choice_segments":[],
			"prefetch":[], "current_segment":{"source":signature,"display_text":signature,"screen_text":true}})
	var display = JSON.print([units, fallback])
	if display != display_signature:
		display_signature = display
		presentation_version += 1
		emit("presentation_snapshot", {"version":presentation_version,"units":units,"overlay_required":fallback})


func restore_fonts(slot):
	var node = slot.reference.get_ref()
	if node == null:
		return
	for key in slot.fonts:
		var font = slot.fonts[key]
		if node.get_font(key) == font.applied:
			if font.existed:
				node.add_font_override(key, font.original)
			else:
				node.remove_font_override(key)
	slot.fonts = {}


func restore(slot):
	var node = slot.reference.get_ref()
	if slot.has("mirror"):
		var mirror = slot.mirror
		if node != null and node.self_modulate == slot.hidden_color:
			node.self_modulate = slot.original_color
		if is_instance_valid(mirror):
			mirror.hide()
			mirror.queue_free()
		slot.erase("mirror")
	restore_fonts(slot)
	if node != null and slot.has("applied") and raw(node) == slot.applied:
		node.text = slot.raw[1]
	slot.erase("applied")


func clear():
	for slot in slots.values():
		restore(slot)
	display_signature = null


func apply_font(node, slot, key, fonts):
	var original = node.get_font(key)
	if original == null or fonts.empty():
		return
	var planned = []
	for row in fonts:
		var path = row.get("path", "")
		if path.is_abs_path() and File.new().file_exists(path):
			var data = DynamicFontData.new()
			data.font_path = path
			planned.append(data)
	if planned.empty():
		return
	var font = original.duplicate() if original is DynamicFont else DynamicFont.new()
	if not original is DynamicFont:
		font.size = int(original.get_height())
		font.font_data = planned.pop_front()
	for font_data in planned:
		font.add_fallback(font_data)
	slot.fonts[key] = {"existed":node.has_font_override(key), "original":original,"applied":font}
	node.add_font_override(key, font)


func fits_plain(node, text):
	var font = node.get_font("font")
	var room = node.rect_size - node.get_stylebox("normal").get_minimum_size()
	var lines = text.split("\n", true)
	if node is Button:
		if node.icon != null or lines.size() != 1:
			return false
		return font.get_string_size(text).x <= room.x and font.get_height() <= room.y
	var height = 0.0
	var count = 0
	for line in lines:
		var measured = font.get_wordwrap_string_size(line, room.x) if node.autowrap and room.x > 0 else font.get_string_size(line)
		if measured.x > room.x:
			return false
		var line_count = int(max(1, ceil(measured.y / max(1, font.get_height()))))
		height += line_count * font.get_height()
		count += line_count
	return height + (count - 1) * node.get_constant("line_spacing") <= room.y and (node.max_lines_visible < 0 or count <= node.max_lines_visible)


func apply_rich(node, slot, update):
	# 3.5 cannot serialize edits made through push_*/add_text. Keep the native
	# document and its event surface intact, and use a non-input child to draw.
	var translation = str(update.translation)
	if translation.find("[") >= 0 or translation.find("]") >= 0:
		restore(slot)
		return false
	var result = ""
	var offset = 0
	var consumed = 0
	var cursor = 0
	for tag in markup.search_all(slot.raw[0]):
		consumed += tag.get_start() - offset
		var boundary = int(translation.length() * consumed / max(1, slot.raw[1].length()))
		result += translation.substr(cursor, boundary - cursor) + tag.get_string()
		cursor = boundary
		offset = tag.get_end()
	var mirror = RichTextLabel.new()
	mirror.set_meta("renpylens_display", true)
	mirror.mouse_filter = Control.MOUSE_FILTER_IGNORE
	mirror.scroll_active = false
	for name in ["default_color", "font_color_shadow"]:
		mirror.add_color_override(name, node.get_color(name))
	for name in ["line_separation", "shadow_offset_x", "shadow_offset_y", "shadow_as_outline"]:
		mirror.add_constant_override(name, node.get_constant(name))
	mirror.add_stylebox_override("normal", node.get_stylebox("normal"))
	for key in ["normal_font", "bold_font", "italics_font", "bold_italics_font", "mono_font"]:
		mirror.add_font_override(key, node.get_font(key))
		apply_font(mirror, {"fonts":{}}, key, update.get("fallback_fonts", []))
	mirror.bbcode_enabled = true
	mirror.bbcode_text = result + translation.substr(cursor)
	restore(slot)
	node.add_child(mirror)
	mirror.set_anchors_and_margins_preset(Control.PRESET_WIDE)
	if mirror.get_content_height() > node.rect_size.y:
		mirror.hide()
		mirror.queue_free()
		return false
	slot.mirror = mirror
	slot.original_color = node.self_modulate
	slot.hidden_color = Color(slot.original_color.r, slot.original_color.g, slot.original_color.b, 0.0)
	mirror.self_modulate = slot.original_color
	node.self_modulate = slot.hidden_color
	return true


func apply(update):
	var slot = slots.get(update.id, {})
	if slot.empty() or slot.source != update.source or slot.revision != update.revision:
		return false
	var node = slot.reference.get_ref()
	if node == null:
		return false
	var value = raw(node)
	if value != slot.raw and value != slot.get("applied"):
		return false
	if not writable(node, slot.raw):
		restore(slot)
		return false
	if node is RichTextLabel:
		return apply_rich(node, slot, update)
	var translation = str(update.translation)
	restore(slot)
	apply_font(node, slot, "font", update.get("fallback_fonts", []))
	if not fits_plain(node, translation):
		restore_fonts(slot)
		return false
	node.text = translation
	slot.applied = raw(node)
	return slot.applied == [null, translation]


func command(message):
	if message.get("command") == "shutdown":
		clear()
		queue_free()
		return
	if message.get("command") != "presentation":
		return
	var result = {"request_id":message.get("request_id"), "error":""}
	match message.get("action", ""):
		"mode":
			embedded = message.get("mode") == "embedded"
			if not embedded:
				clear()
			snapshot()
		"snapshot":
			handshake()
			text_signature = null
			display_signature = null
			snapshot()
		"clear", "invalidate_ui":
			clear()
			snapshot()
		"apply":
			result.applied_unit_ids = []
			if embedded:
				snapshot()
				for update in message.get("units", []):
					if apply(update):
						result.applied_unit_ids.append(update.id)
		_:
			result.error = "Unknown presentation command"
	result.mode = "embedded" if embedded else "overlay"
	emit("presentation_result", result)


func _exit_tree():
	clear()
	control.stop()
	wire.disconnect_from_host()
