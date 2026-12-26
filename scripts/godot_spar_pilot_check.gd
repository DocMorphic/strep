extends SceneTree
## Standalone synthetic regression. Run as described in docs/spar-pilot.md.

const Pilot = preload("res://godot_spar_pilot.gd")
const RATES := [24, 30, 50, 59, 60, 90, 120, 144, 240]


func _initialize() -> void:
	call_deferred("test")


func fixture() -> Array:
	var result := []
	for lag in range(-12, 11):
		var hit := -1.0
		if lag < -3 or lag >= 6:
			hit = 41.25
		elif lag >= 2:
			hit = 58.5
		result.append({"lag": lag, "first": hit, "stop": hit - 1.0 if hit >= 0.0 else -1.0})
	result.append({"lag": Pilot.HOLD, "first": 42.25, "stop": 41.25})
	return result


func test() -> void:
	var model := Pilot.new()
	assert(not model.advance(1.0) and not model.tap() and not model.restart(1.0, false))
	for defect in [null, {}, {"lag": -12}, {"lag": INF}, {"lag": -12, "first": NAN, "stop": 40}]:
		var broken := fixture()
		broken[0] = defect
		assert(not model.setup(107, broken))
	var rows := fixture()
	assert(not model.setup(34, rows) and not model.setup(130, rows))
	assert(not model.setup(107, rows.slice(1)) and not model.setup(107, rows + rows))
	assert(not model.setup(107, rows.slice(0, -1)))
	for bad in [12.0, 40.1, 41.0, 110.0]:
		var copy := rows.duplicate(true)
		copy[0].stop = bad
		assert(not model.setup(107, copy))
	assert(model.setup(107, rows) and not model.setup(107, rows))
	rows[0].first = 100
	assert(model.cases[-12].first == 41.25)
	assert(not model.advance(NAN) and not model.advance(-0.2) and not model.restart(-1, false))
	assert(Pilot.intro(-1.0) == 0.0 and Pilot.intro(12.0) == 24.0)
	var previous := 0.0
	for i in range(1, 12001):
		var current := Pilot.intro(i * 0.001)
		assert(current >= previous and current <= 24.0)
		previous = current
	assert(Pilot.intro(0.00001) < 1.0e-8)
	assert(absf(24.0 - Pilot.intro(11.99999) - 0.00001) < 1.0e-8)
	var n := 0
	for hz in RATES:
		for buffer in [false, true]:
			for tick in range(-1, Pilot.LAST + 1):
				assert(model.restart(37.25, buffer) and not model.tap())
				var t := maxf(0.0, tick - 0.2)
				assert(model.advance((37.25 + t) / Pilot.HZ))
				if tick >= 0:
					assert(model.tap() and not model.tap() and model.pressed == tick)
					assert(model.defense == 0.0)
					assert(model.chosen == (maxi(tick, 12) if buffer else tick))
				var lag := Pilot.HOLD if tick < 0 else model.chosen - Pilot.LEAD
				var row: Dictionary = model.cases[lag]
				while not model.ended:
					assert(model.advance(1.0 / hz))
					assert(model.attack == minf(model.clock, 107.0))
					if model.clock - lag >= 24.0:
						assert(absf(model.defense - minf(model.clock - lag, 107.0)) < 1.0e-6)
				assert(model.outcome.lag == lag and not model.tap())
				assert(model.advance(60.0))
				if row.first < 0:
					assert(model.clock == 107 + maxi(0, lag) and model.defense == 107.0)
				else:
					assert(model.clock == row.stop)
				if tick < 0:
					assert(model.defense == 0.0)
				n += 1
	assert(model.restart(0.0, false) and model.advance(22.0 / 60.0) and model.tap())
	assert(model.chosen == 22)
	assert(model.restart(0.0, false) and model.advance(120.0) and not model.tap())
	assert(model.ended and model.clock == 41.25)
	print("Timing checks passed ", n)
	quit()
