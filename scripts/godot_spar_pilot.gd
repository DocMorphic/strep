extends RefCounted
## Experimental two-clip timing drill, see docs/spar-pilot.md.
## The host binds a table of offline surface queries to its specific pair of clips.
## All clocks below are elapsed 60 Hz frame intervals except advance() in seconds.

const HZ := 60.0
const LEAD := 12
const LAST := 22
const HOLD := 130
const EPS := 1.0e-7
var length := 0
var cases := {}
var clock := 0.0
var pressed := -1
var chosen := -1
var outcome := {}
var ended := false
var attack := 0.0
var defense := 0.0
var finish := 0.0
var assisted := false


func integer_value(x: Variant) -> bool:
	return (x is int or x is float) and is_finite(x) and x == roundf(x)


## Each integer input at 0..22 selects delay input-12. HOLD denotes no input.
## Additional offline delays can be present in the table but are never selected.
func setup(frames: int, rows: Array) -> bool:
	if length != 0 or frames <= 34 or frames >= HOLD:
		return false
	var parsed := {}
	for row in rows:
		if not row is Dictionary or not integer_value(row.get("lag")):
			return false
		var lag := int(row.lag)
		if parsed.has(lag) or lag < -LEAD or (lag > 32 and lag != HOLD):
			return false
		for field in ["stop", "first"]:
			var v: Variant = row.get(field)
			if not (v is float or v is int) or not integer_value(v * 4.0):
				return false
		if row.first == -1:
			if row.stop != -1 or lag == HOLD:
				return false
		elif row.first > frames or row.stop < 34.0 or row.stop != row.first - 1.0:
			return false
		parsed[lag] = row.duplicate(true)
	for tick in LAST + 1:
		if not parsed.has(tick - LEAD):
			return false
	if not parsed.has(HOLD) or parsed[0].first != -1:
		return false
	cases = parsed
	length = frames
	return restart(0.0, false)


func restart(wait_frames: float, buffer_early: bool) -> bool:
	if length == 0 or not is_finite(wait_frames) or wait_frames < 0.0:
		return false
	clock = -wait_frames
	pressed = -1
	chosen = -1
	assisted = buffer_early
	outcome = {}
	ended = false
	finish = length
	_sample()
	return true


func tap() -> bool:
	if length == 0 or clock < -EPS or clock > LAST + EPS or not outcome.is_empty():
		return false
	pressed = ceili(clock - EPS)
	chosen = maxi(pressed, LEAD) if assisted else pressed
	_select(chosen - LEAD)
	_sample()
	return true


func _select(lag: int) -> void:
	outcome = cases[lag]
	finish = outcome.stop if outcome.first >= 0.0 else length + maxi(0, lag)


## Hold until the decision. Compress only the first 24 keys. The derivative
## rises from zero to a peak early in the quiet setup and joins playback at 1.
static func intro(local: float) -> float:
	if local <= 0.0:
		return 0.0
	if local >= LEAD:
		return local + LEAD
	var u := local / LEAD
	return LEAD * (u + 1.0 - (1.0 + 8.0 * u) * pow(1.0 - u, 7))


func _sample() -> void:
	attack = clampf(clock, 0.0, length)
	defense = 0.0 if chosen < 0 else minf(length, intro(clock - chosen))


func advance(seconds: float) -> bool:
	if length == 0 or not is_finite(seconds) or seconds < 0.0:
		return false
	if ended:
		return true
	clock += seconds * HZ
	if clock > LAST + EPS and outcome.is_empty():
		_select(HOLD)
	if clock >= finish - EPS:
		clock = finish
		ended = true
	_sample()
	return true
