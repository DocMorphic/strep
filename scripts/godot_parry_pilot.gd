extends RefCounted
## Shared clip clock for an authored, single parry cue. No collision detection.
## Units are 60 Hz frames except for advance(), which accepts game seconds.

enum Style { RAW, CRISP, HEAVY, FIT }
const HZ := 60.0
const HOLD := [0.0, 3.0, 6.0, 3.0]
const RECOVERY := 36.0

var elapsed := 0.0
var cue := 0.0
var length_frames := 0.0
var style := Style.RAW
var _hold := 0.0


func setup(source_frames: float, cue_frame: float) -> bool:
	if length_frames > 0.0 or not is_finite(source_frames) or not is_finite(cue_frame):
		return false
	if cue_frame <= 0.0 or source_frames < cue_frame + HOLD[Style.FIT] + RECOVERY:
		return false
	length_frames = source_frames
	cue = cue_frame
	return true


func restart(mode: int) -> bool:
	if length_frames == 0.0 or mode < 0 or mode >= HOLD.size():
		return false
	style = mode as Style
	_hold = HOLD[mode]
	elapsed = 0.0
	return true


func duration() -> float:
	return length_frames if style == Style.FIT else length_frames + _hold


func holding() -> bool:
	return elapsed >= cue and elapsed < cue + _hold


## Return true exactly when the cue is crossed in forward playback.
## A hitch can skip every displayed hold frame, but never skips the event.
func advance(seconds: float) -> bool:
	if length_frames == 0.0 or seconds <= 0.0 or not is_finite(seconds):
		return false
	var before := elapsed
	elapsed = minf(duration(), elapsed + seconds * HZ)
	return before < cue and elapsed >= cue


func pose() -> float:
	if elapsed <= cue:
		return elapsed
	var age := elapsed - cue - _hold
	if age <= 0.0:
		return cue
	if style == Style.FIT:
		if age >= RECOVERY:
			return elapsed
		# Smoothly repay the hold. Peak rate is 1 + 1.5 * 3 / 36.
		var u := age / RECOVERY
		return elapsed - _hold * (1.0 - u * u * (3.0 - 2.0 * u))
	return elapsed - _hold


## Seek in game time for review. Seeking emits no event. Before the cue,
## advancing arms a new crossing. Seeking exactly to cue begins the hold.
func seek(frame: float) -> void:
	if is_finite(frame):
		elapsed = clampf(frame, 0.0, duration())
