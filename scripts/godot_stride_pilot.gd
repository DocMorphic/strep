extends RefCounted
## One authored moving cycle, with two checked exits half a cycle apart.
## Input times are measured on the game clock. See docs/stride-pilot.md.

enum Mode { FULL, HALF }
const HZ := 60.0
const EPS := 1.0e-8
const NONE := -1

var tick := 0.0
var request := NONE
var choice := NONE
var mode := Mode.HALF
var first := 0
var period := 0
var half := 0
var tail := 0
var last := 0
var stride_m := 0.0


## All frames are zero-based. The first alternate exit starts halfway
## through the repeated interval. Both exits have equal remaining duration.
func setup(start: int, end: int, final: int, cycles: int, distance: float) -> bool:
	if period or start < 0 or end <= start or final <= end or cycles < 1:
		return false
	if end > 1000000 or final > 1000000 or cycles > 10000:
		return false
	if (end - start) % 2 or not is_finite(distance) or distance <= 0.0:
		return false
	period = end - start
	half = period >> 1
	first = start + half
	tail = final - end
	last = 2 * cycles - 1
	stride_m = distance
	return true


func reset(policy: int) -> bool:
	if not period or policy not in [Mode.FULL, Mode.HALF]:
		return false
	mode = policy as Mode
	tick = 0.0
	request = NONE
	choice = NONE
	return true


func gate(index: int) -> int:
	return first + half * index


func next_gate() -> int:
	if not period:
		return NONE
	if choice != NONE:
		return choice
	var index := maxi(0, ceili((tick - first - EPS) / half))
	if mode == Mode.FULL and index % 2 == 0:
		index += 1
	return mini(index, last)


## An exact gate request can use that gate. An unrequested run takes
## the final full-cycle exit. Split a long update at any known input time.
func press() -> bool:
	if not period or choice != NONE or tick > gate(last) + EPS:
		return false
	request = ceili(tick - EPS)
	choice = next_gate()
	return true


func finish() -> int:
	return gate(last if choice == NONE else choice) + tail


func advance(seconds: float) -> void:
	if not period or not is_finite(seconds) or seconds <= 0.0:
		return
	tick = minf(finish(), tick + seconds * HZ)
	if choice == NONE and tick > gate(last) + EPS:
		choice = last


func leaving() -> bool:
	return choice != NONE and tick >= gate(choice)


func alternate() -> bool:
	return leaving() and choice % 2 == 0


func repeats() -> int:
	if not period:
		return 0
	if leaving():
		return choice >> 1
	return maxi(0, floori((tick - (first - half)) / period))


func pose() -> float:
	return tick - repeats() * period


func offset_m() -> float:
	return stride_m * repeats()
