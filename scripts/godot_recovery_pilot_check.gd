extends SceneTree
## Standalone synthetic regression with no rig or recording dependencies.

const Pilot = preload("res://godot_recovery_pilot.gd")
const RATES := [24, 30, 50, 59, 60, 90, 120, 144, 240]
var failures := 0


func expect(condition: bool, test: String) -> void:
	if not condition:
		failures += 1
		printerr("FAIL ", test)


func rows() -> Array:
	return [
		{"delay": -2, "first": 0.125, "stop": 0.0, "region": "Head"},
		{"delay": -1, "first": 2.0, "stop": 1.875, "region": "Torso"},
		{"delay": 0, "first": null, "stop": null, "region": null},
		{"delay": 1, "first": null, "stop": null, "region": null}
	]


func _initialize() -> void:
	var p := Pilot.new()
	p.reset()
	p.advance(1.0)
	expect(not p.press(1) and p.phase == Pilot.Phase.INVALID, "no table")
	expect(not p.setup([], -4, 4, 3), "empty")
	expect(not p.setup(rows(), -4, 4, 1), "overlapping fallback")
	expect(not p.setup(rows(), -1, 4, 3), "late begin")
	expect(not p.setup(rows().slice(0, 2), -4, 4, 3), "none clear")
	for bad in [
		[0, "first", 0.15], [1, "first", 9.0], [1, "stop", NAN], [1, "region", ""],
		[0, "delay", -2.01], [2, "delay", 1], [1, "delay", INF], [0, "region", 0],
		[2, "stop", 0.0], [0, "first", null], [2, "region", "Head"], [1, "stop", -2.0]
	]:
		var data := rows()
		data[bad[0]][bad[1]] = bad[2]
		expect(not p.setup(data, -4, 4, 3), str(bad))
	var broken := rows()
	broken[0].erase("first")
	expect(not p.setup(broken, -4, 4, 3), "missing")
	broken[0] = rows()[2].duplicate()
	broken[0].delay = -2
	expect(not p.setup(broken, -4, 4, 3), "unsafe hole")
	var table := rows()
	expect(p.setup(table, -4, 4, 3) and p.first_safe == 0, "valid after failures")
	table[0].stop = 2.0
	expect(not p.setup(rows(), -4, 4, 3), "no reinitialization")
	p.advance(-1.0)
	p.advance(INF)
	p.advance(NAN)
	expect(p.tick == -4.0 and not p.press(7), "invalid inputs")
	p.advance(5.1 / Pilot.HZ)
	expect(p.phase == Pilot.Phase.MISSED and p.tick == 1 and not p.press(0), "late")
	p.reset()
	p.advance(2.01 / Pilot.HZ)
	expect(p.press(0) and p.request == -1 and p.pose() == 0.0, "round forward")
	p.advance(4.0)
	expect(p.tick == 1.875 and p.phase == Pilot.Phase.BLOCKED, "clamp across hit")
	var count := 0
	for rate in RATES:
		for mode in 3:
			for t in range(-4, 2):
				p.reset()
				p.advance((t + 4.0) / Pilot.HZ)
				expect(p.press(mode) and not p.press(0), "edge and double tap")
				var requested := maxi(t, -2)
				var start := [requested, maxi(0, requested), 3][mode] as int
				var hit := start < 0
				var stop := [0.0, 1.875][start + 2] as float if hit else float(start + 4)
				expect(p.request == requested and p.launch == start, "schedule")
				for k in rate:
					if p.finished():
						break
					p.advance(1.0 / rate)
					var q := minf(stop, t + (k + 1) * 60.0 / rate)
					expect(absf(p.tick - q) < 1e-6, "clock")
					expect(absf(p.pose() - maxf(0.0, q - start)) < 1e-6, "pose")
				expect(p.phase == (Pilot.Phase.BLOCKED if hit else Pilot.Phase.CLEAR), "outcome")
				p.advance(10.0)
				expect(p.tick == stop and not p.press(mode), "stable end")
				count += 1
	print("Recovery regression: ", count, " schedules, ", failures, " failures")
	quit(1 if failures else 0)
