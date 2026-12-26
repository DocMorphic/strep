extends RefCounted
## Experimental two-foot exit from a repeating backpedal. See docs/backpedal-pilot.md.
## Frame numbers are elapsed intervals at 60 Hz. Both exits start in motion.

const HZ := 60.0
const STEP := 21.0
const PERIOD := 2.0 * STEP
const ITEMS := ["loop", "turn", "turnL", "drive", "driveL"]
const EPS := 1.0e-7
var player: AnimationPlayer
var span := 0.0
var frame := 0.0
var travel := 0.0
var key := "loop"
var lengths := {}
var request := ""
var request_time := -1.0
var start_time := -1.0
var gate := 0.0
var ended := false
var time := 0.0


## The caller supplies one AnimationPlayer with a Run library on a common rig.
## The two step poses must be mirror images separated by step_m along +Z.
func attach(source: AnimationPlayer, step_m: float) -> bool:
	if not is_instance_valid(source) or not source.is_inside_tree() or is_instance_valid(player):
		return false
	if not is_finite(step_m) or step_m <= 0.0:
		return false
	var intervals := {}
	for tag in ITEMS:
		var name := "Run/" + str(tag)
		if not source.has_animation(name):
			return false
		var anim := source.get_animation(name)
		var frames := anim.length * HZ
		if not is_finite(frames) or frames < 1.999 or absf(frames - roundf(frames)) > 0.001:
			return false
		if anim.loop_mode != Animation.LOOP_NONE:
			return false
		intervals[tag] = roundi(frames)
	if intervals.loop != PERIOD or intervals.turn != intervals.turnL or intervals.drive != intervals.driveL:
		return false
	player = source
	span = step_m
	lengths = intervals
	player.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
	player.playback_default_blend_time = 0.0
	restart()
	return true


func restart() -> void:
	frame = 0.0
	travel = 0.0
	key = "loop"
	request = ""
	request_time = -1.0
	start_time = -1.0
	ended = false
	time = 0.0
	gate = 0.0
	if is_instance_valid(player):
		_sample()


## Replace a pending action, or cancel it by passing an empty string.
func choose(tag: String) -> bool:
	if not is_instance_valid(player) or key != "loop" or tag not in ["drive", "turn", ""]:
		return false
	request = tag
	request_time = time
	gate = ceilf((time - EPS) / STEP) * STEP
	if not tag.is_empty() and gate <= time + EPS:
		advance(0.0)
	return true


func advance(seconds: float) -> void:
	if ended or not is_instance_valid(player) or seconds < 0.0 or not is_finite(seconds):
		return
	var next_time := time + seconds * HZ
	if not is_finite(next_time):
		return
	time = next_time
	if key == "loop" and not request.is_empty() and time >= gate - EPS:
		# Keep the fractional excess of a render tick that straddled a step.
		start_time = gate
		var steps := roundi(gate / STEP)
		key = request + ("L" if steps % 2 == 1 else "")
		request = ""
		travel = steps * span
	if key == "loop":
		var cycle := floorf(time / PERIOD)
		frame = time - cycle * PERIOD
		travel = cycle * span * 2.0
	else:
		frame = clampf(time - start_time, 0.0, lengths[key])
		ended = frame >= lengths[key] - EPS
		if ended:
			frame = lengths[key]
			time = start_time + frame
	_sample()


## The pelvis carries local travel. Add travel only once, on a separate parent
## or in the floor shader. Mirrored entries use the half-stride offset.
func _sample() -> void:
	var clip := "Run/" + key
	if player.current_animation != clip:
		player.play(clip, 0.0)
	player.seek(frame / HZ, true)
