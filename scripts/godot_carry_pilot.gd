extends RefCounted
## Two-handed rigid prop, one uninterrupted grip per clip. Units are metres
## and 60 Hz frame numbers. See docs/carry-pilot.md for the contact contract.

const HZ := 60
const POSITION_LIMIT := 0.005
const ANGLE_LIMIT := 2.0 * PI / 180.0
const EPS := 1.0e-8
enum Phase { INVALID, WAITING, HELD, RELEASED }

var first := -1
var last := -1
var end_frame := -1
var max_gap := 0.0
var max_angle := 0.0
var _poses: Array[Transform3D] = []


static func _rigid(t: Transform3D) -> bool:
	if not t.is_finite() or absf(t.basis.determinant() - 1.0) > 0.00005:
		return false
	var g := t.basis.transposed() * t.basis
	for i in 3:
		if not g[i].is_finite() or g[i].distance_to(Basis.IDENTITY[i]) > 0.00005:
			return false
	return true


static func _angle(a: Basis, b: Basis) -> float:
	var q := (a.transposed() * b).get_rotation_quaternion()
	return 2.0 * atan2(Vector3(q.x, q.y, q.z).length(), absf(q.w))


static func _mix(a: Transform3D, b: Transform3D, weight: float) -> Transform3D:
	var q := a.basis.get_rotation_quaternion().slerp(b.basis.get_rotation_quaternion(), weight)
	return Transform3D(Basis(q.normalized()), a.origin.lerp(b.origin, weight))


## Seed is the prop pose in the SAME frame of reference as both hands at start.
## Calibrate at full animation keys, before resampling. Check each hand agrees
## with the other before averaging. A failed initialization leaves no partial clip.
func setup(left: Array, right: Array, start: int, stop: int, seed: Transform3D) -> bool:
	if first >= 0 or start < 0 or stop <= start or stop >= left.size():
		return false
	if left.size() != right.size() or not _rigid(seed):
		return false
	var offsets: Array[Transform3D] = []
	var poses: Array[Transform3D] = []
	var worst_position := 0.0
	var worst_angle := 0.0
	for k in range(start, stop + 1):
		var candidates: Array[Transform3D] = []
		for value in [left[k], right[k]]:
			if not value is Transform3D or not _rigid(value):
				return false
			var hand: Transform3D = value.orthonormalized()
			if k == start:
				offsets.append(hand.inverse() * seed.orthonormalized())
			var predicted := hand * offsets[candidates.size()]
			if not _rigid(predicted):
				return false
			candidates.append(predicted)
		var a := candidates[0]
		var b := candidates[1]
		worst_position = maxf(worst_position, a.origin.distance_to(b.origin))
		worst_angle = maxf(worst_angle, _angle(a.basis, b.basis))
		if worst_position > POSITION_LIMIT or worst_angle > ANGLE_LIMIT:
			return false
		poses.append(seed.orthonormalized() if k == start else _mix(a, b, 0.5))
	_poses = poses
	first = start
	last = stop
	end_frame = left.size() - 1
	max_gap = worst_position
	max_angle = worst_angle
	return true


## The object is stationary outside the grip. Use phase() to validate the clock.
func pose(frame: float) -> Transform3D:
	if _poses.is_empty() or not is_finite(frame):
		return Transform3D.IDENTITY
	var t := clampf(frame - first, 0, last - first)
	var k := floori(t)
	if t == k:
		return _poses[k]
	return _mix(_poses[k], _poses[k + 1], t - k)


## Last grip key is the resting pose for a release. No fake pickup or release
## if the animation starts or ends with the item already in the hands.
func phase(frame: float) -> Phase:
	if first < 0 or not is_finite(frame) or frame < -EPS or frame > end_frame + EPS:
		return Phase.INVALID
	if frame < first - EPS:
		return Phase.WAITING
	if last < end_frame and frame >= last - EPS:
		return Phase.RELEASED
	return Phase.HELD


## Enumerate crossings on (previous, current], including skips. Scrubbing
## backwards is silent. The caller initializes ownership from phase(0).
func events(previous: float, current: float) -> Array[Dictionary]:
	var result: Array[Dictionary] = []
	if first < 0 or not is_finite(previous) or not is_finite(current) or previous >= current:
		return result
	if first > 0 and previous < first - EPS and current >= first - EPS:
		result.append({"frame": first, "held": true})
	if last < end_frame and previous < last - EPS and current >= last - EPS:
		result.append({"frame": last, "held": false})
	return result


## Join two clips on the same clock, with a level stationary interval. Given the
## next actor's local pickup pose, return a yaw and translation of that actor.
## Refuse inconsistent floor height or tilt. Mesh clearance is a separate test.
func placement_for(pickup: Transform3D, pickup_frame: int) -> Dictionary:
	if first < 0 or last >= end_frame or pickup_frame <= last or not _rigid(pickup):
		return {}
	var floor_pose := pose(last)
	var align := floor_pose * pickup.orthonormalized().inverse()
	var yaw := atan2(align.basis.z.x, align.basis.z.z)
	var basis := Basis(Vector3.UP, yaw)
	var offset := floor_pose.origin - basis * pickup.origin
	if absf(offset.y) > 0.00001 or _angle(align.basis, basis) > 0.00001:
		return {}
	offset.y = 0.0
	return {"placement": Transform3D(basis, offset), "ground_frames": pickup_frame - last}
