extends QABotBase
## Example Game QA Routes — Copy into your Godot 4 project as `tests/qa_bot_runner.gd`
## and replace the scene paths / state transitions with your own game's scenes!

func run_game_routes() -> void:
	if routes.has("ui"):
		await _route_main_menu()
	if routes.has("softlock"):
		await _route_softlock_invariants()


func _route_main_menu() -> void:
	var rname := "Route 1: Main Menu & Settings"
	var main_scene_path := str(ProjectSettings.get_setting("application/run/main_scene", ""))
	if main_scene_path == "" or not ResourceLoader.exists(main_scene_path):
		add_issue("CRITICAL", "FUNCTIONAL", "NO_MAIN_SCENE", "title", rname, "ProjectSettings main_scene not found", self, Rect2())
		return
	var packed := load(main_scene_path) as PackedScene
	var inst := packed.instantiate()
	add_child(inst)
	await frames(5)
	pass_check(rname, "Main scene instantiated cleanly")
	await audit_screen("main_scene", rname, inst)
	inst.queue_free()
	await frames(2)


func _route_softlock_invariants() -> void:
	var rname := "Route 2: Universal Stateful Softlock Fuzzer"
	# Replace this toy state dict with your game's real GameState / SaveManager calls!
	var demo := {"quests_done": 0, "dungeon_open": false, "penalty_left": 0, "quests_locked": false}
	var get_actions := func() -> Array:
		var acts: Array = []
		if not demo["quests_locked"]:
			acts.append({"name": "complete_quest", "run": func():
				demo["quests_done"] += 1
				if demo["penalty_left"] > 0:
					demo["penalty_left"] -= 1
				if demo["quests_done"] >= 3 and demo["penalty_left"] == 0:
					demo["dungeon_open"] = true
					demo["quests_locked"] = true
			})
		if demo["dungeon_open"] and demo["penalty_left"] == 0:
			acts.append({"name": "dungeon_die", "run": func():
				demo["penalty_left"] = 2
				demo["quests_locked"] = false
			})
			acts.append({"name": "dungeon_clear", "run": func():
				demo["quests_done"] = 0
				demo["dungeon_open"] = false
				demo["quests_locked"] = false
			})
		return acts
	var check_invariant := func() -> String:
		var can_quest := not demo["quests_locked"]
		var can_dungeon := demo["dungeon_open"] and demo["penalty_left"] == 0
		if not (can_quest or can_dungeon):
			return "0 progression paths available (state=%s)" % str(demo)
		if demo["penalty_left"] > 0 and not can_quest:
			return "Penalty active (%d left) but quest board is locked!" % demo["penalty_left"]
		return ""
	run_stateful_softlock_fuzzer(rname, 30, get_actions, check_invariant)
