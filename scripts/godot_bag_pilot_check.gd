extends SceneTree
## Deterministic side-wall contact tests. Requires the editor binary with assertions.
const Model = preload("res://godot_bag_pilot.gd")


func _initialize() -> void:
    call_deferred("test")


func sample(start: float, reach: float, y := 0.0, x := 0.0) -> Array[PackedVector3Array]:
    var out: Array[PackedVector3Array] = []
    for i in 481:
        var time := i / 240.0
        var fraction := maxf(0.0, 1.0 - absf(time - start) / 0.05)
        var z := lerpf(-0.31, reach, fraction)
        # Multiple points on the same patch must not double the response.
        var point := Vector3(x, y, z)
        out.append(PackedVector3Array([point, point, point - Vector3.BACK * 0.04]))
    return out


func setup_case() -> Model:
    var driver := Model.new()
    var added := driver.add_patch("first", sample(0.25, -0.162))
    assert(added)
    added = driver.add_patch("next", sample(0.65, -0.09))
    assert(added)
    return driver


func test() -> void:
    if not OS.is_debug_build():
        push_error("Use an editor build to enable assertions")
        quit(2)
        return
    var d := setup_case()
    assert(not d.advance(0.1))
    assert(not d.add_patch("first", sample(0.25, -0.17)))
    var bad := sample(0.4, -0.25)
    bad.pop_back()
    assert(not d.add_patch("short", bad))
    bad = sample(0.4, -0.25)
    bad[100] = PackedVector3Array([Vector3.ZERO])
    assert(not d.add_patch("shape", bad))
    bad = sample(0.4, -0.25)
    bad[2][0] = Vector3(NAN, 1, 1)
    assert(not d.add_patch("data", bad))
    assert(not d.restart(Vector3.INF, 45.0))
    assert(not d.restart(Vector3.ZERO, NAN) and not d.restart(Vector3.ZERO, 5))
    var ok := d.restart(Vector3.ZERO, 45.0)
    assert(ok and not d.add_patch("late", sample(0.4, -0.1)))
    assert(not d.advance(-0.5) and not d.advance(INF) and not d.advance(1.01))
    assert(d.tick == 0 and d.hits.is_empty())
    var cases := 0
    var expected := {}
    for mode in ["heavy", "light", "miss"]:
        var rest := Vector3.BACK * 0.30 if mode == "miss" else Vector3.ZERO
        var mass := 22.0 if mode == "light" else 45.0
        for hz in [720, 24, 30, 50, 59, 60, 90, 120, 144, 240]:
            ok = d.restart(rest, mass)
            assert(ok and d.tick == 0 and d.hits.is_empty() and d.depth == 0.0)
            var biggest := 0.0
            var deepest := 0.0
            for i in 2 * hz:
                ok = d.advance(1.0 / hz)
                assert(ok)
                var pivot := d.center + d.axis * Model.LENGTH
                assert(pivot.distance_to(rest + Model.LENGTH * Vector3.UP) < 0.00001)
                assert(absf(d.axis.length() - 1.0) < 0.00001)
                assert(d.center.y >= rest.y - 0.00001)
                if d.depth > 0.0:
                    var xz := Vector2(d.contact.x, d.contact.z)
                    assert(absf(xz.length() - Model.RADIUS) < 0.00001)
                biggest = maxf(biggest, d.center.distance_to(rest))
                deepest = maxf(deepest, d.depth)
            assert(d.tick == 1440)
            if hz == 720:
                print(mode, " ", d.hits, " peak travel ", biggest, " depth ", deepest)
                expected[mode] = [d.hits.duplicate(true), d.center, d.axis]
                assert(deepest < 0.04)
            assert([d.hits, d.center, d.axis] == expected[mode])
            if mode == "miss":
                assert(d.hits.is_empty() and biggest == 0.0)
            else:
                assert(biggest > 0.1 and d.hits[0].part == "first")
                assert(d.hits[0].tick == 174 and d.hits[0].approach > 2.8)
                if mode == "heavy":
                    assert(d.hits.size() == 2 and d.hits[1].part == "next")
                else:
                    assert(d.hits.size() == 1)
            cases += 1
    # In-plane glancing contact, a path outside the top and a short pulse
    # between two 30 Hz render instants.
    var glance := Model.new()
    ok = glance.add_patch("high", sample(0.25, -0.16, 0.61))
    assert(ok)
    var pulse := sample(0.25, -0.26, 0.0, 0.08)
    pulse[60][0] = Vector3(0.08, 0.0, -0.16)
    ok = glance.add_patch("brief", pulse)
    assert(ok)
    ok = glance.restart(Vector3.ZERO, 45.0)
    assert(ok)
    for i in 30:
        glance.advance(1.0 / 30.0)
    assert(glance.hits.size() == 1 and glance.hits[0].part == "brief")
    assert(glance.hits[0].tick == 180 and glance.center.x < 0.0)
    assert(glance.hits[0].approach > 20.0 and glance.depth == 0.0)
    print("Bag checks passed for ", cases, " rate cases and one glancing strike")
    quit()
