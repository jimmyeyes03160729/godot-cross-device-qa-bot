extends QABotBase
## Example Game QA Routes — Copy into your Godot 4 project as `tests/qa_bot_runner.gd`
## and replace the scene paths / state transitions with your own game's scenes!

func run_game_routes() -> void:
	if routes.has("ui"):
		await _route_main_menu()
	if routes.has("softlock"):
		await _route_softlock_invariants()
	if routes.has("story"):
		await _route_story()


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
		var can_quest: bool = not demo["quests_locked"]
		var can_dungeon: bool = demo["dungeon_open"] and demo["penalty_left"] == 0
		if not (can_quest or can_dungeon):
			return "0 progression paths available (state=%s)" % str(demo)
		if demo["penalty_left"] > 0 and not can_quest:
			return "Penalty active (%d left) but quest board is locked!" % demo["penalty_left"]
		return ""
	run_stateful_softlock_fuzzer(rname, 30, get_actions, check_invariant)


## Synthetic example. Real adapters should call their game's dialogue, quest and save APIs.
func _route_story() -> void:
	var candidates := ["npc_a", "npc_b", "npc_c"]
	var first: String = candidates[posmod(run_seed, candidates.size())]
	var second: String = candidates[posmod(run_seed + 1, candidates.size())]
	var demo := {"chapter": 1, "companion": "", "affinity": {}, "quests": {}}
	await run_playthrough("story", func(index: int) -> Dictionary:
		match index:
			0:
				demo.quests["starter"] = true
				demo.chapter += 1
				return {"checkpoint": "Starter quest unlocks chapter 2",
					"checks": {"Chapter cleared": demo.chapter == 2}}
			1:
				_choose_companion(demo, first)
				return {"checkpoint": "Meet the first companion candidate",
					"npc_event": {"npc": first, "kind": "companion", "action": "accept"},
					"checks": {"Companion recorded": demo.companion == first,
						"Affinity awarded": demo.affinity.get(first) == 2}}
			2:
				_choose_companion(demo, second)
				return {"checkpoint": "Respond to a second proposal",
					"npc_event": {"npc": second, "kind": "companion", "action": "retain_existing"},
					"checks": {"Existing companion retained": demo.companion == first,
						"Second candidate affinity awarded": demo.affinity.get(second) == 1}}
			3:
				demo.quests["side_request"] = true
				return {"checkpoint": "Complete the NPC request",
					"npc_event": {"npc": second, "kind": "request", "action": "complete"}}
		var restored: Dictionary = JSON.parse_string(JSON.stringify(demo))
		return {"checkpoint": "Restore the save and check the ending", "status": "cleared",
			"checks": {"Companion survives reload": restored.companion == first,
				"Affinity survives reload": restored.affinity.get(second) == 1,
				"Quest survives reload": restored.quests.get("side_request") == true}}
	)


func _choose_companion(state: Dictionary, npc: String) -> void:
	if state.companion.is_empty():
		state.companion = npc
		state.affinity[npc] = 2
	else:
		state.affinity[npc] = 1
