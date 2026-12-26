extends RefCounted
## Experimental hanging bag, in metres with +Y up. See docs/bag-pilot.md.
## Pass world-space skinned vertex patches at 240 Hz. Point order must stay fixed.
## Only side-wall contact is modeled. The animation does not receive forces.

const HZ := 720
const STRIDE := 3
const RADIUS := 0.19
const HEIGHT := 1.15
const LENGTH := 1.68
const SPRING := 53000.0
const DAMPER := 230.0
const DRAG := 1.02

var axis := Vector3.UP
var center := Vector3.ZERO
var contact := Vector3.ZERO  # point on uncompressed side wall, in bag coordinates
var depth := 0.0
var hits: Array[Dictionary] = []
var tick := 0
var _carry := 0.0
var _pivot := Vector3.ZERO
var _mass := 0.0
var _inertia := 0.0
var _rate := Vector3.ZERO
var _accel := Vector3.ZERO
var _patches: Array[Patch] = []


class Patch:
    var name: String
    var samples: Array[PackedVector3Array]
    var bounds: Array[AABB] = []
    var touching := false

    # Conservative broad phase for every linear interpolation between samples.
    func prepare(label: String, data: Array[PackedVector3Array]) -> bool:
        if data.size() < 2 or data[0].is_empty() or label.is_empty():
            return false
        var prev := AABB()
        for i in data.size():
            var pts := data[i]
            if pts.size() != data[0].size():
                return false
            var box := AABB(pts[0], Vector3.ZERO)
            for p in pts:
                if not p.is_finite():
                    return false
                box = box.expand(p)
            if i > 0:
                bounds.append(prev.merge(box))
            prev = box
        bounds.append(prev)
        name = label
        samples = data
        return true


## Register all patches before starting. The caller retains immutable samples.
func add_patch(label: String, data: Array[PackedVector3Array]) -> bool:
    if _mass > 0.0:
        return false
    for other in _patches:
        if other.name == label or other.samples.size() != data.size():
            return false
    var patch := Patch.new()
    if not patch.prepare(label, data):
        return false
    _patches.append(patch)
    return true


## The mass range and the step size are specific to this experiment.
func restart(rest: Vector3, mass_kg: float) -> bool:
    if not rest.is_finite() or not is_finite(mass_kg) or mass_kg < 17.0 or mass_kg > 45.0:
        return false
    _mass = mass_kg
    _inertia = _mass * (LENGTH * LENGTH + HEIGHT * HEIGHT / 12.0 + RADIUS * RADIUS / 4.0)
    _pivot = rest + Vector3.UP * LENGTH
    axis = Vector3.UP
    _rate = Vector3.ZERO
    _carry = 0.0
    tick = 0
    hits.clear()
    for patch in _patches:
        patch.touching = false
    _evaluate()
    return true


## Never skip contact on a low render rate. Submit bounded elapsed times.
func advance(seconds: float) -> bool:
    if not is_finite(seconds) or seconds < 0.0 or seconds > 1.0 or _mass <= 0.0:
        return false
    _carry += seconds * HZ
    var steps := floori(_carry + 1.0e-8)
    _carry -= steps
    for step in steps:
        _rate += _accel / HZ
        axis = (axis + _rate / HZ).normalized()
        _rate -= axis * axis.dot(_rate)
        tick += 1
        _evaluate()
    return true


func _evaluate() -> void:
    center = _pivot - axis * LENGTH
    depth = 0.0
    contact = Vector3.ZERO
    _accel = (Vector3.UP - axis * axis.y) * (_mass * LENGTH * 9.81 / _inertia) - DRAG * _rate
    var half := axis.abs() * (HEIGHT * 0.5) + Vector3.ONE * RADIUS
    var outer := AABB(center - half, 2.0 * half).grow(0.00001)
    for patch in _patches:
        @warning_ignore("integer_division")
        var k := mini(tick / STRIDE, patch.samples.size() - 1)
        if not patch.bounds[k].intersects(outer):
            patch.touching = false
            continue
        _press(patch, k)


func _press(patch: Patch, k: int) -> void:
    var a := patch.samples[k]
    var b := patch.samples[mini(k + 1, patch.samples.size() - 1)]
    var alpha := float(tick % STRIDE) / STRIDE
    var deepest := 0.0
    var normal := Vector3.ZERO
    var pt := Vector3.ZERO
    var index := -1
    for i in a.size():
        var p := a[i].lerp(b[i], alpha)
        var r := p - center
        var y := r.dot(axis)
        if absf(y) >= HEIGHT * 0.5 - deepest:
            continue
        var radial := r - axis * y
        var dist := radial.length()
        var d := minf(RADIUS - dist, HEIGHT * 0.5 - absf(y))
        if d > deepest and dist > 1.0e-7:
            deepest = d
            pt = p
            normal = -radial / dist
            index = i
    if index < 0:
        patch.touching = false
        return

    var arm := pt - _pivot
    # At first contact exactly on a sample, use the incoming segment.
    # An immediate reversal can otherwise cancel the entire impulse.
    var delta := b[index] - a[index]
    if not patch.touching and k > 0 and tick == k * STRIDE:
        delta = a[index] - patch.samples[k - 1][index]
    var relative := delta * (float(HZ) / STRIDE) - axis.cross(_rate).cross(arm)
    var closing := relative.dot(normal)
    # Fade in damping over the first 12 mm of padding. No tensile force.
    var load_n := maxf(0.0, SPRING * deepest + DAMPER * closing * minf(1.0, deepest / 0.012))
    _accel += arm.cross(normal * load_n).cross(axis) / _inertia
    if not patch.touching and load_n > 0.0:
        hits.append({"part": patch.name, "tick": tick, "approach": closing})
        patch.touching = true
    if deepest > depth:
        depth = deepest
        var local := Quaternion(axis, Vector3.UP) * (pt - center)
        contact = Vector3(local.x, 0.0, local.z).normalized() * RADIUS + Vector3.UP * local.y
