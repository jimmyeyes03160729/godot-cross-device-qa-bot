class_name QABotBase
extends Node
## Reusable Godot 4 Cross-Device QA Bot Base Class
## -----------------------------------------------------------------------------
## Extend this class in your own game (e.g. `tests/qa_bot_runner.gd`) and
## override `run_game_routes()` to drive your game's screens, interactions,
## softlock checks, and randomized fuzzing routes!
##
## Built-in detectors:
##   - SAFE_AREA_TOP_CLIP / SAFE_AREA_BOTTOM_CLIP (Portrait Dynamic Island & Home Bar)
##   - SAFE_AREA_LEFT_CLIP / SAFE_AREA_RIGHT_CLIP (Mobile Landscape Dynamic Island)
##   - OFFSCREEN_X / OFFSCREEN_Y / MODAL_TOO_WIDE
##   - TEXT_TRUNCATED / TEXT_ELLIPSIS / FONT_TOO_SMALL
##   - LOW_CONTRAST_STATE (WCAG relative luminance across CheckBox states)
##   - Viewport PNG screenshot capture + structured JSON output

const TOL := 2.5
const MIN_READABLE_FONT := 9

var device_id: String = "pc_720p"
var win_size: Vector2i = Vector2i(1280, 720)
var portrait: bool = false
var mobile: bool = false
var safe_top: float = 0.0
var safe_bottom: float = 0.0
var safe_left: float = 0.0
var safe_right: float = 0.0
var out_dir: String = ""
var capture_screenshots: bool = true
var routes: Array[String] = ["ui", "gameplay", "softlock", "fuzz"]
var run_seed: int = 20260101
var paper_bg_color: Color = Color("#F6EEDC")

var issues: Array[Dictionary] = []
var checks_passed: int = 0
var checks_failed: int = 0
var screens_audited: Array[Dictionary] = []
var route_log: Array[Dictionary] = []
var playthroughs: Array[Dictionary] = []
var _seen_keys: Dictionary = {}


func _ready() -> void:
	_parse_args()
	call_deferred("_run_all")


func _parse_args() -> void:
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--qa-device="):
			device_id = a.substr(12)
		elif a.begins_with("--win="):
			var parts := a.substr(6).split("x")
			if parts.size() == 2:
				win_size = Vector2i(maxi(320, int(parts[0])), maxi(320, int(parts[1])))
		elif a == "--portrait" or a == "--portrait=1" or a == "--portrait=true":
			portrait = true
			mobile = true
		elif a == "--portrait=0" or a == "--portrait=false":
			portrait = false
		elif a == "--mobile" or a == "--mobile=1" or a == "--mobile=true":
			mobile = true
		elif a == "--mobile=0" or a == "--mobile=false":
			mobile = false
		elif a.begins_with("--qa-safe-top="):
			safe_top = maxf(0.0, float(a.substr(14)))
		elif a.begins_with("--qa-safe-bottom="):
			safe_bottom = maxf(0.0, float(a.substr(17)))
		elif a.begins_with("--qa-safe-left="):
			safe_left = maxf(0.0, float(a.substr(15)))
		elif a.begins_with("--qa-safe-right="):
			safe_right = maxf(0.0, float(a.substr(16)))
		elif a.begins_with("--out="):
			out_dir = a.substr(6)
		elif a == "--capture=0":
			capture_screenshots = false
		elif a.begins_with("--seed="):
			run_seed = int(a.substr(7))
		elif a.begins_with("--paper-bg="):
			paper_bg_color = Color(a.substr(11))
		elif a.begins_with("--routes="):
			routes.clear()
			for r in a.substr(9).split(","):
				var t := r.strip_edges()
				if t != "":
					routes.append(t)
	if DisplayServer.get_name() == "headless":
		capture_screenshots = false


func frames(n: int = 3) -> void:
	for _i in range(n):
		await get_tree().process_frame


## Override if your game has a custom LayoutMode autoload
func apply_device_viewport() -> void:
	var lm := get_tree().root.get_node_or_null("LayoutMode")
	if lm != null:
		if lm.has_method("set_mobile_ui"):
			lm.set_mobile_ui(mobile)
		if lm.has_method("set_qa_safe_area"):
			lm.set_qa_safe_area(safe_top, safe_bottom, safe_left, safe_right)
		if lm.has_method("set_portrait"):
			lm.set_portrait(portrait)
	var root := get_tree().root
	root.size = win_size
	root.content_scale_mode = Window.CONTENT_SCALE_MODE_CANVAS_ITEMS
	root.content_scale_aspect = Window.CONTENT_SCALE_ASPECT_EXPAND
	root.content_scale_size = Vector2i(540, 960) if portrait else Vector2i(1280, 720)
	if DisplayServer.get_name() != "headless":
		DisplayServer.window_set_size(win_size)
	await frames(4)


## Override this in your subclass to implement your game's playtest routes!
func run_game_routes() -> void:
	pass


## Override to skip specific controls (e.g., intentionally fanned bottom hand cards)
func is_exempt_from_bottom_clip(_c: Control) -> bool:
	return false


func _run_all() -> void:
	seed(run_seed)
	if out_dir != "":
		DirAccess.make_dir_recursive_absolute(out_dir)
		DirAccess.make_dir_recursive_absolute(out_dir.path_join("screenshots"))
	await apply_device_viewport()
	var vis := get_viewport().get_visible_rect().size
	print("[QABot] device=%s seed=%d win=%s visible=%s portrait=%s mobile=%s safe=(%.0f,%.0f,%.0f,%.0f)" % [
		device_id, run_seed, win_size, vis, portrait, mobile, safe_top, safe_bottom, safe_left, safe_right
	])
	await run_game_routes()
	_write_result_json(vis)
	print("[QABot] Done device=%s passed=%d failed=%d issues=%d" % [device_id, checks_passed, checks_failed, issues.size()])
	get_tree().quit(0)


func audit_screen(screen_id: String, route_name: String, scope: Node, ignore_subtree: Control = null) -> void:
	var vp := get_viewport().get_visible_rect().size
	var shot_path := await capture_screen(screen_id)
	var before_cnt := issues.size()

	for n in scope.find_children("*", "Control", true, false):
		var c := n as Control
		if not c.is_visible_in_tree() or c.modulate.a < 0.05:
			continue
		if ignore_subtree != null and (c == ignore_subtree or ignore_subtree.is_ancestor_of(c)):
			continue
		var r := c.get_global_rect()
		if r.size.x < 2.0 or r.size.y < 2.0:
			continue
		var interactive: bool = c is BaseButton or c is LineEdit
		var texty: bool = (c is Label and c.text.strip_edges() != "") or (c is RichTextLabel and c.get_parsed_text().strip_edges() != "") or (c is Button and c.text.strip_edges() != "")
		if not interactive and not texty:
			continue
		var sc := _scroll_ancestor(c)
		if sc != null and not r.intersects(sc.get_global_rect()):
			continue
		var exempt_bot := is_exempt_from_bottom_clip(c)

		# 1. Safe Area checks (Portrait top/bottom, Mobile Landscape left/right)
		if portrait and sc == null:
			if safe_top > 0.0 and r.position.y < safe_top - TOL and r.end.y > 4.0:
				add_issue("HIGH", "SAFE_AREA", "SAFE_AREA_TOP_CLIP", screen_id, route_name,
					"元件 %s 頂端 y=%d 被上方動態島／瀏海遮住（safe_top=%d）" % [label_of(c), int(r.position.y), int(safe_top)], c, r, shot_path)
			if not exempt_bot and safe_bottom > 0.0 and r.end.y > vp.y - safe_bottom + TOL and r.position.y < vp.y - 2.0:
				add_issue("MEDIUM", "SAFE_AREA", "SAFE_AREA_BOTTOM_CLIP", screen_id, route_name,
					"元件 %s 底端 y=%d 落入底部 Home Bar 安全區" % [label_of(c), int(r.end.y)], c, r, shot_path)
		elif not portrait and mobile and sc == null:
			if safe_left > 0.0 and r.position.x < safe_left - TOL and r.end.x > 4.0:
				add_issue("HIGH", "SAFE_AREA", "SAFE_AREA_LEFT_CLIP", screen_id, route_name,
					"橫式手機元件 %s 左端 x=%d 被左側動態島遮住（safe_left=%d）" % [label_of(c), int(r.position.x), int(safe_left)], c, r, shot_path)
			if safe_right > 0.0 and r.end.x > vp.x - safe_right + TOL and r.position.x < vp.x - 2.0:
				add_issue("MEDIUM", "SAFE_AREA", "SAFE_AREA_RIGHT_CLIP", screen_id, route_name,
					"橫式手機元件 %s 右端 x=%d 落入右側安全區（safe_right=%d）" % [label_of(c), int(r.end.x), int(safe_right)], c, r, shot_path)

		# 2. Offscreen clip checks
		if sc == null:
			if r.position.x < -TOL or r.end.x > vp.x + TOL:
				add_issue("HIGH", "LAYOUT", "OFFSCREEN_X", screen_id, route_name,
					"元件 %s 水平超出畫面（x=%d..%d, 螢幕寬=%d）" % [label_of(c), int(r.position.x), int(r.end.x), int(vp.x)], c, r, shot_path)
			if not exempt_bot and (r.position.y < -TOL or r.end.y > vp.y + TOL):
				add_issue("HIGH", "LAYOUT", "OFFSCREEN_Y", screen_id, route_name,
					"元件 %s 垂直超出畫面（y=%d..%d, 螢幕高=%d）" % [label_of(c), int(r.position.y), int(r.end.y), int(vp.y)], c, r, shot_path)

		# 3. Text truncation & font size checks
		if c is Label:
			var lb := c as Label
			if lb.max_lines_visible > 0 and lb.get_line_count() > lb.max_lines_visible:
				add_issue("MEDIUM", "TEXT", "TEXT_TRUNCATED", screen_id, route_name,
					"文字被限制行數截斷（%d/%d 行）：%s" % [lb.max_lines_visible, lb.get_line_count(), label_of(lb)], lb, r, shot_path)
			elif lb.text_overrun_behavior != TextServer.OVERRUN_NO_TRIMMING and lb.autowrap_mode == TextServer.AUTOWRAP_OFF:
				var f := lb.get_theme_font("font")
				var fsz := lb.get_theme_font_size("font_size")
				if f != null and fsz > 0 and f.get_string_size(lb.text, HORIZONTAL_ALIGNMENT_LEFT, -1, fsz).x > r.size.x + 6.0:
					add_issue("MEDIUM", "TEXT", "TEXT_ELLIPSIS", screen_id, route_name,
						"單行文字過長出現「...」截斷：%s" % label_of(lb), lb, r, shot_path)
			var fsz2 := lb.get_theme_font_size("font_size")
			if fsz2 > 0 and fsz2 < MIN_READABLE_FONT:
				add_issue("LOW", "TEXT", "FONT_TOO_SMALL", screen_id, route_name,
					"字體過小（%dpx < %dpx）：%s" % [fsz2, MIN_READABLE_FONT, label_of(lb)], lb, r, shot_path)

		# 4. Five-state contrast checks for CheckBoxes on light backgrounds
		if c is CheckBox:
			check_checkbox_contrast(c as CheckBox, screen_id, route_name, shot_path)

	screens_audited.append({
		"screen": screen_id,
		"route": route_name,
		"screenshot": shot_path,
		"issues_found": issues.size() - before_cnt,
	})


func check_checkbox_contrast(cb: CheckBox, screen_id: String, route_name: String, shot_path: String = "") -> void:
	var bg_lum := _rel_lum(paper_bg_color)
	for state_key in ["font_color", "font_pressed_color", "font_hover_color", "font_hover_pressed_color", "font_focus_color"]:
		var col: Color = cb.get_theme_color(state_key)
		var cr := _contrast_ratio(bg_lum, _rel_lum(col))
		if cr < 2.6:
			add_issue("HIGH", "CONTRAST", "LOW_CONTRAST_STATE", screen_id, route_name,
				"核取方塊 %s 在狀態 %s 顏色過淺（#%s，對比度僅 %.2f，點擊後易變白看不清）" % [label_of(cb), state_key, col.to_html(false), cr],
				cb, cb.get_global_rect(), shot_path)


func capture_screen(screen_id: String) -> String:
	if not capture_screenshots or out_dir == "":
		return ""
	await RenderingServer.frame_post_draw
	var img := get_viewport().get_texture().get_image()
	if img == null or img.is_empty():
		return ""
	var rel := "screenshots/%s_%s.png" % [device_id, screen_id]
	img.save_png(out_dir.path_join(rel))
	return rel


func pass_check(route_name: String, detail: String) -> void:
	checks_passed += 1
	route_log.append({"status": "PASS", "route": route_name, "detail": detail})


## Universal Stateful Softlock Fuzzer
## -----------------------------------------------------------------------------
## Pass:
##   - route_name: String label
##   - steps: Number of random actions to execute sequentially (e.g. 40)
##   - get_actions_fn: Callable() -> Array[Dictionary] of {"name": String, "run": Callable}
##   - check_invariant_fn: Callable() -> String (return "" if valid, or error reason if softlocked!)
## Automatically logs the exact seed + action trace if any unknown softlock is discovered!
func run_stateful_softlock_fuzzer(route_name: String, steps: int, get_actions_fn: Callable, check_invariant_fn: Callable) -> bool:
	var history: Array[String] = []
	for step_i in range(steps):
		var avail: Array = get_actions_fn.call()
		if avail.is_empty():
			var trace := " -> ".join(history.slice(maxi(0, history.size() - 12)))
			add_issue("CRITICAL", "SOFTLOCK", "UNIVERSAL_SOFTLOCK_NO_ACTION", "softlock_fuzzer", route_name,
				"Softlock discovered at step %d: 0 valid actions available! (seed=%d) | Trace: %s" % [step_i, run_seed, trace], self, Rect2())
			return false
		var pick: Dictionary = avail[randi() % avail.size()]
		var aname := str(pick.get("name", "action"))
		var fn: Callable = pick["run"]
		fn.call()
		history.append("%d:%s" % [step_i, aname])
		var violation := str(check_invariant_fn.call())
		if violation != "":
			var trace := " -> ".join(history.slice(maxi(0, history.size() - 12)))
			add_issue("CRITICAL", "SOFTLOCK", "UNIVERSAL_SOFTLOCK_INVARIANT", "softlock_fuzzer", route_name,
				"Softlock invariant failed at step %d: %s (seed=%d) | Trace: %s" % [step_i, violation, run_seed, trace], self, Rect2())
			return false
	pass_check(route_name, "Stateful softlock fuzzer passed %d random steps (seed=%d)" % [steps, run_seed])
	return true


## The project supplies one player action at a time and checks its actual outcome.
## Each callback returns a checkpoint, a status, and optional checks and NPC event IDs.
func run_playthrough(route_id: String, step: Callable, max_steps: int = 600) -> Dictionary:
	var run := {"route": route_id, "seed": run_seed, "status": "blocked",
		"checkpoints": [], "npc_events": [], "detail": "Action limit reached"}
	playthroughs.append(run)
	for index in range(maxi(1, max_steps)):
		await frames(1)
		var outcome: Dictionary = await step.call(index)
		var checkpoint := str(outcome.get("checkpoint", ""))
		if not checkpoint.is_empty():
			run.checkpoints.append(checkpoint)
			print("[Playthrough] %s seed=%d %s" % [route_id, run_seed, checkpoint])
		var checks: Dictionary = outcome.get("checks", {})
		var failed: Array = checks.keys().filter(func(label): return checks[label] != true)
		if not failed.is_empty():
			run.detail = "Checks failed: " + ", ".join(PackedStringArray(failed))
			break
		var event: Dictionary = outcome.get("npc_event", {})
		if not event.is_empty():
			run.npc_events.append(event.duplicate(true))
		match str(outcome.get("status", "continue")):
			"continue": continue
			"cleared", "defeated":
				run.status = str(outcome["status"])
				run.detail = str(outcome.get("detail", ""))
				pass_check(route_id, "Playthrough ended: %s" % run.status)
				return run
			"blocked":
				run.detail = str(outcome.get("detail", "No next action"))
			_:
				run.detail = "Invalid playthrough status: %s" % str(outcome["status"])
		break
	var location := str(run.checkpoints.back()) if not run.checkpoints.is_empty() else "Start"
	add_issue("HIGH", "FUNCTIONAL", "PLAYTHROUGH_BLOCKED", "playthrough_" + route_id, route_id,
		"%s | %s (seed=%d)" % [location, run.detail, run_seed], self, Rect2())
	return run


func add_issue(severity: String, category: String, code: String, screen_id: String, route_name: String, message: String, node: Node, rect: Rect2, screenshot: String = "") -> void:
	var npath := str(node.get_path()) if node != null and node.is_inside_tree() else ""
	var key := "%s|%s|%s|%s" % [screen_id, code, _norm_path(npath), message.substr(0, 32)]
	if _seen_keys.has(key):
		return
	_seen_keys[key] = true
	checks_failed += 1
	issues.append({
		"device": device_id,
		"severity": severity,
		"category": category,
		"code": code,
		"screen": screen_id,
		"route": route_name,
		"message": message,
		"node_path": npath,
		"rect": [int(rect.position.x), int(rect.position.y), int(rect.size.x), int(rect.size.y)],
		"screenshot": screenshot,
	})
	print("QA_ISSUE [%s/%s @%s:%s] %s" % [severity, code, device_id, screen_id, message])


func label_of(n: Node) -> String:
	var t := ""
	if n is Label or n is Button:
		t = n.text
	elif n is RichTextLabel:
		t = n.get_parsed_text()
	t = t.replace("\n", " ").strip_edges()
	return ("%s「%s」" % [n.get_class(), t.substr(0, 26)]) if t != "" else "%s(%s)" % [n.get_class(), n.name]


func _scroll_ancestor(c: Control) -> ScrollContainer:
	var p := c.get_parent()
	while p != null:
		if p is ScrollContainer:
			return p
		p = p.get_parent()
	return null


func _rel_lum(c: Color) -> float:
	var f := func(v: float) -> float:
		return v / 12.92 if v <= 0.03928 else pow((v + 0.055) / 1.055, 2.4)
	return 0.2126 * f.call(c.r) + 0.7152 * f.call(c.g) + 0.0722 * f.call(c.b)


func _contrast_ratio(l1: float, l2: float) -> float:
	return (maxf(l1, l2) + 0.05) / (minf(l1, l2) + 0.05)


func _norm_path(p: String) -> String:
	var r := RegEx.create_from_string("@[A-Za-z]+@\\d+|\\d+")
	return r.sub(p, "#", true)


func _write_result_json(vis: Vector2) -> void:
	if out_dir == "":
		return
	var payload := {
		"device_id": device_id,
		"window_size": [win_size.x, win_size.y],
		"viewport_size": [int(vis.x), int(vis.y)],
		"portrait": portrait,
		"mobile": mobile,
		"safe_top": safe_top,
		"safe_bottom": safe_bottom,
		"safe_left": safe_left,
		"safe_right": safe_right,
		"checks_passed": checks_passed,
		"checks_failed": checks_failed,
		"screens_audited": screens_audited,
		"route_log": route_log,
		"playthroughs": playthroughs,
		"issues": issues,
	}
	var f := FileAccess.open(out_dir.path_join("result_%s.json" % device_id), FileAccess.WRITE)
	if f != null:
		f.store_string(JSON.stringify(payload, "  "))
		f.close()
