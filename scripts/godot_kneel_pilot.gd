extends RefCounted
## Experimental playback for the fitted C26/C27 kneel. See docs/kneel-pilot.md.
## The source file carries all travel in its pelvis. Only the scan repeats.

const HZ := 60.0
const START := 116.0
const END := 200.0
const EXIT := 208.0
const LAST := 289.0
const FADE := 10.0

enum State { ENTER, SCAN, SPRINT, DONE }
var state := State.ENTER
var frame := 0.0
var age := 0.0
var phase := 0.0
var reactive := true
var player: AnimationPlayer
var rig: Skeleton3D
var bones := PackedInt32Array()
var anchors: Array[Quaternion] = []
var offsets: Array[Quaternion] = []


## The caller supplies one fresh instance with its own player. No other mixer
## should write to this skeleton while the driver owns it.
func attach(actor: Node, immediate := true) -> bool:
	if not is_instance_valid(actor) or not actor.is_inside_tree() or is_instance_valid(player):
		return false
	var players := actor.find_children("*", "AnimationPlayer", true, false)
	var rigs := actor.find_children("*", "Skeleton3D", true, false)
	if players.size() != 1 or rigs.size() != 1:
		return false
	var mixer := players[0] as AnimationPlayer
	var skeleton := rigs[0] as Skeleton3D
	var upper := skeleton.find_bone("spine_01")
	if upper < 0:
		return false
	var clip := StringName()
	for candidate in mixer.get_animation_list():
		if candidate.begins_with("Strep"):
			if not clip.is_empty():
				return false
			clip = candidate
	if clip.is_empty() or absf(mixer.get_animation(clip).length * HZ - LAST) > 0.001:
		return false

	player = mixer
	rig = skeleton
	player.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
	player.play(clip)
	player.seek(EXIT / HZ, true)
	bones.clear()
	anchors.clear()
	offsets.clear()
	for i in rig.get_bone_count():
		var parent := i
		while parent >= 0 and parent != upper:
			parent = rig.get_bone_parent(parent)
		if parent == upper:
			bones.append(i)
			anchors.append(rig.get_bone_pose_rotation(i).normalized().inverse())
			offsets.append(Quaternion.IDENTITY)
	reactive = immediate
	restart()
	return true


func restart() -> void:
	if not is_instance_valid(player):
		return
	state = State.ENTER
	frame = 0.0
	age = 0.0
	phase = 0.0
	player.seek(0.0, true)


func release() -> bool:
	if state != State.SCAN or not is_instance_valid(player) or not is_instance_valid(rig):
		return false
	state = State.SPRINT
	phase = frame
	age = 0.0
	advance(0.0)
	return true


static func launch_frame(t: float) -> float:
	# Integral of 2 - smoothstep(t / 6), returning to source speed at 100 ms.
	return EXIT + (t * 2.0 - t * t * t / 36.0 + t * t * t * t / 432.0 if t < 6.0 else t + 3.0)


func advance(seconds: float) -> void:
	if state == State.DONE or not is_instance_valid(player) or not is_instance_valid(rig):
		return
	var df := seconds * HZ
	if df < 0.0 or not is_finite(df):
		return
	match state:
		State.ENTER, State.SCAN:
			frame += df
			if frame >= START:
				state = State.SCAN
				frame = wrapf(frame, START, END)
		State.SPRINT:
			age += df
			frame = minf(LAST, launch_frame(age) if reactive else phase + age)
			if frame >= LAST:
				state = State.DONE
	if state != State.SPRINT or not reactive or age >= FADE:
		player.seek(frame / HZ, true)
		return

	# Keep following the moving scan during the fade. Express each orientation
	# relative to the beginning of push-off, then apply it to the moving exit.
	var remaining := 1.0 - smoothstep(0.0, FADE, age)
	player.seek(wrapf(phase + age, START, END) / HZ, true)
	for i in bones.size():
		var q := rig.get_bone_pose_rotation(bones[i]).normalized() * anchors[i]
		offsets[i] = Quaternion.IDENTITY.slerp(q.normalized(), remaining)
	player.seek(frame / HZ, true)
	for i in bones.size():
		var target := rig.get_bone_pose_rotation(bones[i])
		rig.set_bone_pose_rotation(bones[i], (offsets[i] * target).normalized())
