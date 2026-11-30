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
	var rname := "Route 2: Softlock & Progression Invariants"
	# Add your own game-state invariant checks here!
	# Example:
	#   GameState.trigger_death_penalty()
	#   GameState.complete_recovery_task_1()
	#   assert(not GameState.recovery_tasks_locked, "Softlock!")
	pass_check(rname, "Softlock invariant hook ready (customize for your game)")
