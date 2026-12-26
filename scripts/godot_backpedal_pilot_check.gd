extends SceneTree
## Standalone regression with synthetic motion. See docs/backpedal-pilot.md.

const Driver = preload("res://godot_backpedal_pilot.gd")
const LENGTHS := {"loop": 42, "turn": 100, "turnL": 100, "drive": 151, "driveL": 151}
const SPAN := 1.125


func _initialize() -> void:
	call_deferred("test")


func fixture() -> AnimationPlayer:
	var actor := Node3D.new()
	root.add_child(actor)
	var body := Node3D.new()
	body.name = "Body"
	actor.add_child(body)
	var player := AnimationPlayer.new()
	actor.add_child(player)
	var library := AnimationLibrary.new()
	for tag in LENGTHS:
		var anim := Animation.new()
		anim.length = LENGTHS[tag] / Driver.HZ
		var track := anim.add_track(Animation.TYPE_POSITION_3D)
		anim.track_set_path(track, NodePath("Body"))
		var lead := -1.0 if tag.ends_with("L") else 1.0
		var sign_z := -1.0 if tag.begins_with("drive") else 1.0
		for i in range(LENGTHS[tag] + 1):
			var x := lead * cos(PI * i / Driver.STEP)
			var z := i * SPAN / Driver.STEP
			if i > 1:
				z = (1 + sign_z * (i - 1)) * SPAN / Driver.STEP
			anim.position_track_insert_key(track, i / Driver.HZ, Vector3(x, 0, z))
		library.add_animation(tag, anim)
	player.add_animation_library("Run", library)
	return player


func test() -> void:
	var d := Driver.new()
	var player := fixture()
	var body := player.get_parent().get_node("Body") as Node3D
	assert(not d.choose("turn") and not d.attach(null, SPAN))
	assert(not d.attach(player, NAN) and not d.attach(player, -1.0))
	var loop := player.get_animation("Run/loop")
	loop.loop_mode = Animation.LOOP_LINEAR
	assert(not d.attach(player, SPAN))
	loop.loop_mode = Animation.LOOP_NONE
	loop.length = 43.0 / Driver.HZ
	assert(not d.attach(player, SPAN))
	loop.length = 42.0 / Driver.HZ
	var ok := d.attach(player, SPAN)
	assert(ok and not d.attach(player, SPAN))
	d.advance(-1.0)
	d.advance(NAN)
	assert(d.frame == 0.0 and not d.choose("jump"))
	var count := 0
	for rate: float in [30.0, 60.0, 90.0, 144.0]:
		for i in 168:
			var at := 84.0 + i / 4.0
			var step := 4 + ceili(i / 84.0)
			var gate := 21.0 * step
			for action in ["turn", "drive"]:
				d.restart()
				d.advance(at / 60.0)
				assert(absf(d.travel + body.position.z - SPAN * at / 21) < 0.00001)
				ok = d.choose(action)
				assert(ok)
				var ticks := 0
				while d.key == "loop" and ticks < 120:
					d.advance(1.0 / rate)
					ticks += 1
				var expected := at + ticks * 60.0 / rate - gate
				assert(d.key == action + ("L" if step % 2 == 1 else ""))
				assert(d.start_time == gate and absf(d.frame - expected) < 0.00001)
				assert(expected >= -0.00001 and expected < 60.0 / rate + 0.00001)
				assert(d.travel == step * SPAN and not d.choose("turn"))
				var lead := -1.0 if step % 2 else 1.0
				var before := cos(floorf(expected) * PI / 21)
				var after := cos(ceilf(expected) * PI / 21)
				var dx := lerpf(before, after, fposmod(expected, 1.0))
				assert(absf(body.position.x - lead * dx) < 0.00001)
				var local_z := expected
				if action == "drive" and expected > 1.0:
					local_z = 2.0 - expected
				assert(absf(body.position.z - local_z * SPAN / 21) < 0.00001)
				d.advance(20.0)
				assert(d.ended and d.frame == LENGTHS[d.key])
				count += 1
	d.restart()
	d.advance(5.5 / 60.0)
	ok = d.choose("drive") and d.choose("")
	d.advance(1.0)
	assert(ok and d.key == "loop")
	ok = d.choose("turn") and d.choose("drive")
	d.advance(1.0)
	assert(ok and d.key == "drive" and absf(d.frame - 41.5) < 0.00001)
	player.get_parent().free()
	d.advance(1.0)
	assert(not d.choose("drive"))
	print("Backpedal checks passed for ", count, " requests")
	quit()
