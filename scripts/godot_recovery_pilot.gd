extends RefCounted
## One precomputed 60 Hz recovery clip against one deterministic sweep.
## The host must bind the contact table to the precise clip and obstacle.
## No collision detection happens here. See docs/recovery-pilot.md.

enum Mode { DIRECT, QUEUE, WAIT }
enum Phase { INVALID, READY, BUFFERED, RISING, BLOCKED, CLEAR, MISSED }
const HZ := 60
const NONE := 2147483647
const EPS := 1.0e-8
const SUBSTEPS := 8

var tick := 0.0
var request := NONE
var launch := NONE
var first_safe := NONE
var region := ""
var phase := Phase.INVALID
var _begin := 0
var _first := 0
var _last := 0
var _end := 0
var _wait := 0
var _limit := 0.0
var _rows: Array = []


static func _number(x: Variant) -> bool:
	return (x is int or x is float) and is_finite(float(x))


## Each row is an integer launch time and either three null fields or
## the first colliding sample, its preceding sample and the body region.
## Require a continuous safe suffix. Conservative WAIT needs its own
## verified, later launch outside the request window.
func setup(rows: Array, begin: int, length: int, wait_start: int) -> bool:
	if not _rows.is_empty() or rows.is_empty() or length <= 0 or wait_start >= NONE:
		return false
	var earliest := NONE
	var safe := NONE
	var staged: Array = []
	for item in rows:
		if not item is Dictionary or not item.has_all(["delay", "first", "stop", "region"]):
			return false
		if not _number(item.delay) or item.delay < begin or item.delay >= wait_start:
			return false
		if staged.is_empty():
			earliest = int(item.delay)
		if item.delay != earliest + staged.size():
			return false
		if item.first == null:
			if item.stop != null or item.region != null:
				return false
			safe = mini(safe, int(item.delay))
		else:
			if safe != NONE or not _number(item.first) or not _number(item.stop):
				return false
			if not item.region is String or item.region.strip_edges().is_empty():
				return false
			if item.stop < item.delay or item.first > item.delay + length:
				return false
			if item.first * SUBSTEPS != roundf(item.first * SUBSTEPS):
				return false
			if (item.first - item.stop) * SUBSTEPS != 1.0:
				return false
		staged.append(item.duplicate())
	if safe == NONE:
		return false
	_rows = staged
	_begin = begin
	_first = earliest
	_last = _first + staged.size() - 1
	_end = length
	_wait = wait_start
	first_safe = safe
	reset()
	return true


func reset() -> void:
	if _rows.is_empty():
		return
	request = NONE
	launch = NONE
	region = ""
	tick = _begin
	phase = Phase.READY
	_limit = _last


## A tap during pre-roll is buffered to the first admissible start.
## Only quantize the decision. Sample the resulting animation continuously.
func press(mode: int) -> bool:
	if phase != Phase.READY or mode < Mode.DIRECT or mode > Mode.WAIT:
		return false
	request = maxi(_first, ceili(tick - EPS))
	launch = request
	if mode == Mode.QUEUE:
		launch = maxi(launch, first_safe)
	elif mode == Mode.WAIT:
		launch = _wait
	_limit = launch + _end
	if launch != _wait:
		var row: Dictionary = _rows[launch - _first]
		if row.stop != null:
			_limit = row.stop
			region = row.region
	_update()
	return true


func _update() -> void:
	if tick >= _limit and launch != NONE:
		phase = Phase.CLEAR if region.is_empty() else Phase.BLOCKED
	elif launch != NONE:
		phase = Phase.RISING if tick >= launch else Phase.BUFFERED


func finished() -> bool:
	return phase in [Phase.CLEAR, Phase.BLOCKED, Phase.MISSED]


func advance(seconds: float) -> void:
	if phase == Phase.INVALID or finished() or not is_finite(seconds) or seconds <= 0.0:
		return
	var candidate := tick + seconds * HZ
	if launch == NONE and candidate > _last + EPS:
		phase = Phase.MISSED
	tick = _limit if candidate >= _limit - EPS else candidate
	_update()


func pose() -> float:
	return 0.0 if launch == NONE else clampf(tick - launch, 0.0, _end)
