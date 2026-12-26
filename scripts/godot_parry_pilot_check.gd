extends SceneTree
## Standalone timing regression. No mesh, mocap or renderer required.

const Pilot = preload("res://godot_parry_pilot.gd")
const RATES := [24, 30, 50, 59, 60, 90, 120, 144, 240]
const PHASES := 256
# Inner endpoints of the numerically bounded 10 mm approach, in 60 Hz frames.
const ENTER := 39.82663
const EXIT := 40.69778
const CUE := 40.25
const END := 123.0
const EPS := 1.0e-8
var failures := 0


func expect(condition: bool, test: String) -> void:
	if not condition:
		if failures < 8:
			push_error(test)
		failures += 1


func boundaries(p: Pilot) -> void:
	expect(not p.restart(0) and not p.advance(1.0), "uninitialized")
	for values in [[INF, CUE], [NAN, CUE], [END, NAN], [END, INF], [END, 0.0], [79.0, CUE]]:
		expect(not p.setup(values[0], values[1]), "bad setup")
	expect(p.setup(END, CUE) and not p.setup(END + 1.0, CUE), "setup")
	expect(p.restart(Pilot.Style.FIT), "fit")
	p.seek(20.0)
	expect(not p.restart(-1) and not p.restart(4) and p.elapsed == 20.0, "bad mode")
	for seconds in [0.0, -0.5, NAN, INF]:
		expect(not p.advance(seconds) and p.elapsed == 20.0, "bad delta")
	p.seek(NAN)
	expect(p.elapsed == 20.0, "bad seek")
	for mode in 4:
		expect(p.restart(mode), "restart")
		var delay := float([0, 3, 6, 3][mode])
		var duration := END + float([0, 3, 6, 0][mode])
		expect(p.duration() == duration, "duration")
		p.seek(-1.0)
		expect(p.elapsed == 0.0 and p.advance(CUE / 60.0), "exact arrival")
		expect(p.pose() == CUE and p.holding() == (delay > 0.0), "cue")
		expect(not p.advance(delay / 60.0) and not p.holding() and p.pose() == CUE, "end hold")
		p.seek(200.0)
		expect(p.pose() == END and not p.advance(1.0), "end clamp")
		p.seek(CUE)
		expect(not p.advance(1.0), "no event after seek to cue")
		p.seek(CUE - 1.0)
		expect(p.advance(0.25) and not p.holding() and p.pose() > CUE, "250 ms hitch")
		p.seek(CUE - 1.0)
		expect(p.advance(9.0) and p.pose() == END and not p.advance(1.0), "end hitch")
		p.seek(0.0)
		var prev := 0.0
		for i in range(1, int(duration * 32) + 1):
			var t := i / 32.0
			p.seek(t)
			var pose := p.pose()
			var rate := (pose - prev) * 32.0
			expect(rate >= -EPS and rate <= (1.125 if mode == 3 else 1.0) + EPS, "rate")
			if t <= CUE:
				expect(pose == t, "prelude")
			elif t <= CUE + delay:
				expect(pose == CUE, "stopped")
			elif mode < 3:
				expect(pose == t - delay, "constant delay")
			elif t >= 79.25:
				expect(pose == t, "fit finish")
			elif t == 61.25:
				expect(pose == 59.75, "fit halfway")
			prev = pose


## Uniformly shift the first update within one display interval. No jitter.
## Count endpoints that show a close pose separately from cue events.
func sweep(p: Pilot, hz: int, mode: int) -> int:
	var visible := 0
	var step := 60.0 / hz
	for phase in PHASES:
		var offset := (phase + 0.5) / PHASES
		p.restart(mode)
		var events := 0
		var seen := false
		for i in 3 * hz:
			var dt := (offset if i == 0 else 1.0) / hz
			if p.advance(dt):
				events += 1
			var pose := p.pose()
			if pose >= ENTER and pose <= EXIT:
				seen = true
			if p.elapsed == p.duration():
				break
		expect(p.pose() == END and events == 1, "cue count")
		# Independent first eligible display time and bounds on the exit.
		var first := (ceilf(ENTER / step - offset) + offset) * step
		var lag := float([0, 3, 6, 3][mode])
		var end := EXIT + lag
		if mode == 3:
			# In the first half frame of the recovery, catch-up is under 0.002 frame.
			end -= 0.002
		expect(not (seen and first > EXIT + lag) and (seen or first > end), "window")
		if seen:
			visible += 1
	expect(mode == 0 or visible == PHASES, "held approach missed")
	return visible


func _initialize() -> void:
	var p := Pilot.new()
	boundaries(p)
	for hz in RATES:
		var counts := []
		for mode in 4:
			counts.append(sweep(p, hz, mode))
		print(hz, " Hz, approaches visible out of ", PHASES, " (raw/crisp/heavy/fit) ", counts)
	print(RATES.size() * 4 * PHASES, " timing trials, ", failures, " failures.")
	quit(1 if failures else 0)
