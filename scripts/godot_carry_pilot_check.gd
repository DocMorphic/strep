extends SceneTree
## Standalone synthetic regression. See docs/carry-pilot.md.

const Pilot = preload("res://godot_carry_pilot.gd")
const RATES := [24, 30, 50, 59, 60, 90, 120, 144, 240]
var failures := 0


func expect(condition: bool, test: String) -> void:
	if not condition:
		failures += 1
		printerr("FAIL ", test)


func target(k: float) -> Transform3D:
	var q := Basis(Vector3(0, 1, 0), 2.8 + k * 0.08)
	return Transform3D(q, Vector3(k * 0.04, 0.5, 0.0))


func grip(sign_x: int) -> Transform3D:
	return Transform3D(Basis(Vector3.RIGHT, sign_x * 0.7), Vector3(0.18 * sign_x, 0.1, 0.04))


func matches(a: Transform3D, b: Transform3D) -> bool:
	return a.origin.distance_to(b.origin) < 0.000005 and Pilot._angle(a.basis, b.basis) < 0.00001


func _initialize() -> void:
	var placement := Transform3D(Basis(Vector3.UP, 2.2), Vector3(2, 0, -3))
	var left := []
	var right := []
	var placed_l := []
	var placed_r := []
	for k in 21:
		left.append(target(k) * grip(-1))
		right.append(target(k) * grip(1))
		placed_l.append(placement * left[k])
		placed_r.append(placement * right[k])
	var p := Pilot.new()
	var other := Pilot.new()
	var seed := target(3)
	expect(p.phase(0) == Pilot.Phase.INVALID, "uninitialized")
	expect(not p.setup([], [], 0, 1, seed), "empty")
	expect(not p.setup(left, [], 0, 1, seed), "missing hand")
	expect(not p.setup(left, right, -1, 1, seed), "negative")
	expect(not p.setup(left, right, 1, 1, seed), "duration")
	expect(not p.setup(left, right, 0, 21, seed), "past end")
	expect(not p.setup(left, right, 3, 10, seed.scaled(Vector3.ONE * 2)), "scaled seed")
	for fault in [
		null, 2.5, Transform3D(Basis.FLIP_X, Vector3.ZERO),
		Transform3D(Basis.IDENTITY, Vector3(NAN, 1, 0)),
		Transform3D(Basis(Vector3.RIGHT, Vector3(0.5, 1, 0), Vector3.BACK), Vector3.ZERO),
		right[5].translated(Vector3(0.006, 0, 0)),
		target(5) * Transform3D(Basis(Vector3.UP, 0.04), Vector3.ZERO) * grip(1),
	]:
		var broken := right.duplicate()
		broken[5] = fault
		expect(not p.setup(left, broken, 3, 10, seed), "invalid pose " + str(fault))
		expect(p.first == -1, "rollback")
	expect(p.setup(left, right, 3, 10, seed), "valid")
	expect(not p.setup(left, right, 0, 20, target(0)), "immutable")
	expect(other.setup(placed_r, placed_l, 3, 10, placement * seed), "placed")
	expect(p.phase(0) == Pilot.Phase.WAITING and p.phase(3) == Pilot.Phase.HELD, "pickup")
	expect(p.phase(9.9) == Pilot.Phase.HELD and p.phase(10) == Pilot.Phase.RELEASED, "release")
	for t in [NAN, INF, -INF, -0.5, 21.0]:
		expect(p.phase(t) == Pilot.Phase.INVALID, "invalid clock")
	expect(p.events(15, 2).is_empty() and p.events(2, NAN).is_empty(), "silent rewind")
	var both: Array[Dictionary] = [{"frame": 3, "held": true}, {"frame": 10, "held": false}]
	expect(p.events(0, 20) == both, "skip")
	for hz in RATES:
		var frame := 0.0
		var emitted := []
		while frame < 20.0:
			var next := frame + 60.0 / float(hz)
			emitted.append_array(p.events(frame, next))
			expect(matches(p.pose(frame), target(clampf(frame, 3, 10))), "interpolate")
			expect(matches(placement * p.pose(frame), other.pose(frame)), "rigid placement")
			frame = next
		expect(emitted == both, "events " + str(hz))
	var drop := Pilot.new()
	var take := Pilot.new()
	expect(drop.setup(left, right, 0, 8, target(0)), "start held")
	expect(take.setup(placed_l, placed_r, 12, 20, placement * target(12)), "finish held")
	expect(drop.events(-1, 30) == [{"frame": 8, "held": false}], "no fake start")
	expect(take.events(-1, 30) == [{"frame": 12, "held": true}], "no fake end")
	expect(drop.placement_for(seed, 8).is_empty(), "no overlap")
	expect(take.placement_for(seed, 25).is_empty(), "no release")
	expect(drop.placement_for(seed.translated(Vector3.UP), 12).is_empty(), "height")
	expect(drop.placement_for(seed.rotated_local(Vector3.RIGHT, 0.1), 12).is_empty(), "tilt")
	var join := drop.placement_for(take.pose(12), 12)
	expect(join.get("ground_frames") == 4, "floor time")
	expect(matches(join.get("placement", Transform3D.IDENTITY) * take.pose(12), drop.pose(8)), "join")
	if failures == 0:
		print("Carry pilot checks passed at ", RATES.size(), " rates.")
	quit(1 if failures else 0)
