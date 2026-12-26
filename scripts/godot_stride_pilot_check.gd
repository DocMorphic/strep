extends SceneTree
## Standalone timing and indexing regression. No GLBs required.

const Pilot = preload("res://godot_stride_pilot.gd")
const RATES := [24, 30, 50, 59, 60, 90, 120, 144, 240]
const STEP_M := 3.4365014767720545
var failures := 0


func expect(condition: bool, label: String) -> void:
	if not condition:
		if failures < 10:
			push_error(label)
		failures += 1


func boundaries(p: Pilot) -> void:
	expect(not p.reset(1) and not p.press() and p.next_gate() == Pilot.NONE, "uninitialized")
	expect(not p.setup(10, 11, 12, 3, 1.0), "odd loop")
	expect(not p.setup(-1, 15, 20, 1, 1.0), "negative start")
	expect(not p.setup(0, 0, 120, 1, 1.0), "zero length")
	expect(not p.setup(1, 3, 3, 3, 1.0), "empty stop")
	expect(not p.setup(1, 3, 4, 0, 1.0), "no cycles")
	for v in [0.0, -1.0, NAN, INF]:
		expect(not p.setup(0, 60, 120, 1, v), "bad distance")
	expect(p.setup(146, 230, 444, 3, STEP_M), "setup")
	expect(not p.setup(30, 90, 180, 2, 1.0) and not p.reset(-1), "reset")
	for dt in [0.0, -1.0, NAN, INF]:
		p.advance(dt)
		expect(p.tick == 0.0, "bad step")
	for i in 6:
		for jitter in [-0.01, 0.0, 0.01]:
			p.reset(Pilot.Mode.HALF)
			p.advance((188 + i * 42 + jitter) / 60.0)
			if i == 5 and jitter > 0.0:
				expect(not p.press() and p.choice == 5 and p.request == -1, "late")
			else:
				expect(p.press() and p.choice == i + int(jitter > 0.0), "fractional")
			p.advance(30.0)
			expect(p.tick == p.finish() and not p.press(), "hitch")
	p.reset(Pilot.Mode.FULL)
	p.advance(30.0)
	expect(p.tick == 612 and p.choice == 5 and p.pose() == 444, "automatic last stop")


func replay(p: Pilot, hz: int, mode: int, t: int, want: int) -> void:
	p.reset(mode)
	# Exercise multiple wraps, including a partial frame for input.
	var dt := 1.0 / hz
	for i in int(t * hz / 60.0):
		p.advance(dt)
	p.advance(maxf(0.0, (t - p.tick) / 60.0))
	expect(p.press() and p.choice == want and p.request == t, "gate selection")
	expect(not p.press(), "duplicate")
	var gate := 188 + 42 * want
	var end := gate + 214
	var alt := want % 2 == 0
	var count := want >> 1
	expect(p.finish() == end, "finish")
	var ok := true
	for i in 12 * hz:
		p.advance(dt)
		var out := p.tick >= gate
		var cycles := count if out else maxi(0, floori((p.tick - 146.0) / 84.0))
		ok = ok and p.repeats() == cycles and p.leaving() == out
		ok = ok and p.alternate() == (out and alt)
		ok = ok and absf(p.offset_m() - cycles * STEP_M) < 1e-8
		ok = ok and absf(p.pose() + 84.0 * cycles - p.tick) < 1e-8
		ok = ok and p.pose() >= 0.0 and p.pose() <= (402.0 if p.alternate() else 444.0)
		if p.tick == end:
			break
	expect(ok and p.tick == end, "phase mapping")
	expect(p.pose() == (402.0 if alt else 444.0), "last pose")


func _initialize() -> void:
	var p := Pilot.new()
	boundaries(p)
	var trials := 0
	var total := [0, 0]
	var peak := [0, 0]
	for mode in 2:
		var allowed := [230, 314, 398] if mode == 0 else [188, 230, 272, 314, 356, 398]
		for t in range(147, 399):
			var gate := 0
			for time in allowed:
				if time >= t:
					gate = time
					break
			total[mode] += gate - t
			peak[mode] = maxi(peak[mode], gate - t)
			for hz in RATES:
				replay(p, hz, mode, t, int((gate - 188) / 42.0))
				trials += 1
	expect(total == [10458, 5166] and peak == [83, 41], "delay summary")
	print(trials, " stride schedules, ", failures, " failures.")
	quit(1 if failures else 0)
