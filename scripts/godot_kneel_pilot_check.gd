extends SceneTree
## Standalone synthetic regression. Run as described in docs/kneel-pilot.md.

const Driver = preload("res://godot_kneel_pilot.gd")


func _initialize() -> void:
	call_deferred("test")


func fixture() -> Node:
	var actor := Node3D.new()
	var rig := Skeleton3D.new()
	rig.name = "Rig"
	actor.add_child(rig)
	for bone in ["pelvis", "spine_01", "Head", "foot"]:
		rig.add_bone(bone)
	rig.set_bone_parent(1, 0)
	rig.set_bone_parent(2, 1)
	rig.set_bone_parent(3, 0)
	var player := AnimationPlayer.new()
	actor.add_child(player)
	var anim := Animation.new()
	anim.length = Driver.LAST / Driver.HZ
	for bone in ["Head", "foot"]:
		var track := anim.add_track(Animation.TYPE_ROTATION_3D)
		anim.track_set_path(track, NodePath("Rig:" + bone))
		for f in [0, 116, 137, 179, 200, 208, 221, 289]:
			var q := Quaternion.IDENTITY
			if f == 137 or f == 179:
				q = Quaternion(Vector3.UP, 0.5 if f == 137 else -0.5)
			if f >= 208:
				q = Quaternion(Vector3.RIGHT, 0.1 + (f - 208) * 0.01)
			anim.rotation_track_insert_key(track, f / Driver.HZ, q)
	var library := AnimationLibrary.new()
	library.add_animation("Strep", anim)
	player.add_animation_library("", library)
	root.add_child(actor)
	return actor


func test() -> void:
	var actor := fixture()
	var d := Driver.new()
	assert(not d.attach(null) and not d.release())
	var ok := d.attach(actor)
	assert(ok and not d.attach(actor) and d.bones == PackedInt32Array([1, 2]))
	d.advance(-1.0)
	d.advance(NAN)
	assert(d.frame == 0.0 and not d.release())
	for i in 168:
		d.restart()
		var phase := 116.0 + i * 0.5
		d.advance((168.0 + phase) / 60.0)
		assert(absf(d.frame - phase) < 0.00001)
		# Reference the ongoing scan, including a wrap if it crosses 200.
		var live := wrapf(phase + 6.0, 116.0, 200.0)
		d.player.seek(live / 60.0, true)
		var scan := d.rig.get_bone_pose_rotation(2)
		d.player.seek(phase / 60.0, true)
		var start := d.rig.get_bone_pose_rotation(2)
		var accepted := d.release()
		assert(accepted and not d.release() and d.frame == 208.0)
		assert(d.rig.get_bone_pose_rotation(2).angle_to(start) < 0.001)
		d.advance(0.1)
		assert(absf(d.frame - 217.0) < 0.00001)
		var foot := d.rig.get_bone_pose_rotation(3)
		assert(foot.angle_to(Quaternion(Vector3.RIGHT, 0.19)) < 0.001)
		var delta := scan * Quaternion(Vector3.RIGHT, -0.1)
		var expected := Quaternion.IDENTITY.slerp(delta, 0.352) * foot
		assert(d.rig.get_bone_pose_rotation(2).angle_to(expected) < 0.001)
		d.advance(4.0 / 60.0)
		assert(d.rig.get_bone_pose_rotation(2).angle_to(Quaternion(Vector3.RIGHT, 0.23)) < 0.001)
		d.advance(5.0)
		assert(d.state == Driver.State.DONE and d.frame == 289.0)
	actor.free()
	d.advance(1.0)
	assert(not d.release())
	var baseline := fixture()
	d = Driver.new()
	ok = d.attach(baseline, false)
	assert(ok)
	d.advance(140.0 / 60.0)
	ok = d.release()
	assert(ok)
	d.advance(0.1)
	assert(absf(d.frame - 146.0) < 0.00001)
	baseline.free()
	print("Kneel checks passed for 168 release phases and the wait baseline")
	quit()
