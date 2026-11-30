extends Node
## Reusable Godot 4 Autoload: Dynamic Island 4-Edge Safe Area + Mobile Auto-Rotation
## -----------------------------------------------------------------------------
## Register this script as an Autoload named `LayoutMode` in Project Settings.
## - Desktop PC: portrait=false, mobile=false, all safe_*() == 0.0 (zero impact)
## - Mobile Portrait / Landscape: automatically watches `get_window().size_changed`,
##   switches between PORTRAIT_BASE (540x960) and LANDSCAPE_BASE (1280x720), emits
##   `layout_changed(is_portrait)`, and computes logical safe_top/bottom/left/right
##   from `DisplayServer.get_display_safe_area()` (with QA Bot CLI overrides!).

signal layout_changed(is_portrait: bool)

const LANDSCAPE_BASE := Vector2i(1280, 720)
const PORTRAIT_BASE := Vector2i(540, 960)

var _is_portrait: bool = false
var _is_mobile_ui: bool = false
var _qa_safe_top: float = -1.0
var _qa_safe_bottom: float = -1.0
var _qa_safe_left: float = -1.0
var _qa_safe_right: float = -1.0
var _is_qa_bot: bool = false


func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	_detect_initial_mode()
	if _is_mobile_ui:
		_apply_window_scale()
		_connect_orientation_watch()


func _detect_initial_mode() -> void:
	var force_p := false
	var force_l := false
	var force_m := false
	for a in OS.get_cmdline_user_args():
		if a in ["--portrait", "--portrait=1", "--portrait=true"]:
			force_p = true
			force_m = true
		elif a in ["--portrait=0", "--portrait=false"]:
			force_l = true
		elif a in ["--mobile", "--mobile=1", "--mobile=true"]:
			force_m = true
		elif a == "--qa-bot":
			_is_qa_bot = true
		elif a.begins_with("--qa-safe-top="):
			_qa_safe_top = float(a.substr(14))
		elif a.begins_with("--qa-safe-bottom="):
			_qa_safe_bottom = float(a.substr(17))
		elif a.begins_with("--qa-safe-left="):
			_qa_safe_left = float(a.substr(15))
		elif a.begins_with("--qa-safe-right="):
			_qa_safe_right = float(a.substr(16))

	if OS.has_feature("ios") or OS.has_feature("android"):
		force_m = true
		var ws := get_window().size
		if not force_l and ws.y >= ws.x:
			force_p = true

	_is_portrait = force_p and not force_l
	_is_mobile_ui = force_m


func _connect_orientation_watch() -> void:
	if _is_qa_bot or DisplayServer.get_name() == "headless":
		return
	if not (OS.has_feature("ios") or OS.has_feature("android") or (OS.has_feature("web") and _is_mobile_ui)):
		return
	var win := get_window()
	if win != null and not win.size_changed.is_connected(_on_window_resized):
		win.size_changed.connect(_on_window_resized)


func _on_window_resized() -> void:
	var win := get_window()
	if win == null or win.size.x <= 0 or win.size.y <= 0:
		return
	var want_p := win.size.y >= win.size.x
	if want_p != _is_portrait:
		set_portrait(want_p)


func is_portrait() -> bool: return _is_portrait
func is_mobile_ui() -> bool: return _is_mobile_ui
func is_mobile_landscape() -> bool: return _is_mobile_ui and not _is_portrait
func base_size() -> Vector2i: return PORTRAIT_BASE if _is_portrait else LANDSCAPE_BASE


func set_mobile_ui(enabled: bool) -> void:
	_is_mobile_ui = enabled


func set_qa_safe_area(t: float, b: float, l: float = -1.0, r: float = -1.0) -> void:
	_qa_safe_top = t
	_qa_safe_bottom = b
	_qa_safe_left = l
	_qa_safe_right = r


func set_portrait(enabled: bool) -> void:
	if _is_portrait == enabled:
		return
	_is_portrait = enabled
	if enabled:
		_is_mobile_ui = true
	_apply_window_scale()
	layout_changed.emit(_is_portrait)


func _apply_window_scale() -> void:
	if DisplayServer.get_name() == "headless":
		return
	var win := get_window()
	if win == null:
		return
	win.content_scale_mode = Window.CONTENT_SCALE_MODE_CANVAS_ITEMS
	win.content_scale_aspect = Window.CONTENT_SCALE_ASPECT_EXPAND
	win.content_scale_size = base_size()


func safe_top() -> float:
	if not _is_portrait:
		return 0.0
	if _qa_safe_top >= 0.0:
		return _qa_safe_top
	return _read_safe_inset("top", 56.0)


func safe_bottom() -> float:
	if not _is_portrait:
		return 0.0
	if _qa_safe_bottom >= 0.0:
		return _qa_safe_bottom
	return _read_safe_inset("bottom", 34.0)


func safe_left() -> float:
	if _is_portrait or not _is_mobile_ui:
		return 0.0
	if _qa_safe_left >= 0.0:
		return _qa_safe_left
	return _read_safe_inset("left", 0.0)


func safe_right() -> float:
	if _is_portrait or not _is_mobile_ui:
		return 0.0
	if _qa_safe_right >= 0.0:
		return _qa_safe_right
	return _read_safe_inset("right", 0.0)


func _read_safe_inset(edge: String, fallback: float) -> float:
	if DisplayServer.get_name() == "headless":
		return fallback
	var win := get_window()
	if win == null:
		return fallback
	var win_sz := Vector2(win.size)
	var vis_sz := get_viewport().get_visible_rect().size
	if win_sz.x <= 0.0 or win_sz.y <= 0.0 or vis_sz.x <= 0.0 or vis_sz.y <= 0.0:
		return fallback
	var sa := DisplayServer.get_display_safe_area()
	match edge:
		"top":
			return maxf(fallback, float(sa.position.y) * (vis_sz.y / win_sz.y) + 6.0) if sa.position.y > 0 else fallback
		"bottom":
			var b := win_sz.y - float(sa.position.y + sa.size.y)
			return maxf(fallback, b * (vis_sz.y / win_sz.y) + 4.0) if b > 0.0 else fallback
		"left":
			return float(sa.position.x) * (vis_sz.x / win_sz.x) + 6.0 if sa.position.x > 0 else fallback
		"right":
			var r := win_sz.x - float(sa.position.x + sa.size.x)
			return r * (vis_sz.x / win_sz.x) + 6.0 if r > 0.0 else fallback
	return fallback
