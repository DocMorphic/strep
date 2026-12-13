# Measure a Studio run/roll/recovery clip in an isolated Godot editor project.
# Copy this script and one GLB to a fresh project root, then run in that directory:
# godot --headless --editor --import
# godot --headless --script res://godot_prompt_floor_probe.gd -- kaykit-before.glb
# Append --require-clear to exit nonzero on any sample below the Y=0 floor.
# Append --dense to check at 960 Hz instead of 120 Hz and save a separate report.
extends SceneTree

const LENGTH := 5
const GAP_M := 0.03
var hz := 120


func _initialize():
    call_deferred("probe")


# Cache the ordinary editor import's mesh buffers once. Each Skin uses its own
# bind index table, including skeleton helpers outside the authored role list.
class Surface:
    var points: PackedVector3Array
    var joints: PackedInt32Array
    var weights: PackedFloat32Array
    var bones: Array[int] = []
    var inverse_bind: Array[Transform3D] = []
    var influences: int

    func prepare(rig: Skeleton3D, skin: Skin, arrays: Array) -> bool:
        if arrays[Mesh.ARRAY_BONES] == null or arrays[Mesh.ARRAY_WEIGHTS] == null:
            return false
        points = arrays[Mesh.ARRAY_VERTEX]
        joints = arrays[Mesh.ARRAY_BONES]
        weights = arrays[Mesh.ARRAY_WEIGHTS]
        if points.is_empty() or joints.size() != weights.size() or joints.size() % points.size() != 0:
            return false
        influences = int(joints.size() / points.size())
        for j in skin.get_bind_count():
            var bone := skin.get_bind_bone(j)
            if not skin.get_bind_name(j).is_empty():
                bone = rig.find_bone(skin.get_bind_name(j))
            if bone < 0 or bone >= rig.get_bone_count():
                return false
            bones.append(bone)
            inverse_bind.append(skin.get_bind_pose(j))
        for v in points.size():
            var total := 0.0
            for influence in influences:
                var index := v * influences + influence
                if weights[index] > 0.0 and (joints[index] < 0 or joints[index] >= bones.size()):
                    return false
                total += weights[index]
            if not is_finite(total) or total <= 0.0:
                return false
        return true

    func minimum_y(world: Array[Transform3D]) -> float:
        var transforms: Array[Transform3D] = []
        for j in bones.size():
            transforms.append(world[bones[j]] * inverse_bind[j])
        var lowest := INF
        for v in points.size():
            var y := 0.0
            for influence in influences:
                var index := v * influences + influence
                if weights[index] > 0.0:
                    y += weights[index] * (transforms[joints[index]] * points[v]).y
            if not is_finite(y):
                return NAN
            lowest = minf(lowest, y)
        return lowest


func fail(message: String):
    push_error(message)
    quit(1)


func window_stats(heights: Array[float], start: int, end: int) -> Dictionary:
    var lowest := start
    var highest := start
    var below := 0
    var above := 0
    var gap_run := 0
    var longest_gap := 0
    for i in range(start, end):
        if heights[i] < heights[lowest]:
            lowest = i
        if heights[i] > heights[highest]:
            highest = i
        if heights[i] < 0.0:
            below += 1
        if heights[i] > GAP_M:
            above += 1
            gap_run += 1
            longest_gap = maxi(longest_gap, gap_run)
        else:
            gap_run = 0
    return {
        "samples": end - start, "below_floor_samples": below,
        "max_depth_m": maxf(0.0, -heights[lowest]), "minimum_y_m": heights[lowest],
        "minimum_at_s": float(lowest) / hz, "maximum_y_m": heights[highest],
        "maximum_at_s": float(highest) / hz, "above_3cm_samples": above,
        "longest_above_3cm_samples": longest_gap
    }


func probe():
    var args: Array[String] = []
    args.assign(OS.get_cmdline_user_args())
    var require_clear := args.has("--require-clear")
    args.erase("--require-clear")
    if args.has("--dense"):
        hz = 960
        args.erase("--dense")
    if args.size() != 1 or args[0].get_file() != args[0] or args[0].get_extension() != "glb":
        fail("Pass a project root GLB filename, optionally followed by --require-clear and --dense.")
        return
    var roll_start := 2 * hz
    var rise_start := int(3.5 * hz)
    var path := "res://" + args[0]
    var packed := load(path) as PackedScene
    if packed == null:
        fail("Import the GLB with the Godot editor before probing.")
        return
    var model := packed.instantiate()
    root.add_child(model)
    await process_frame
    var players := model.find_children("*", "AnimationPlayer", true, false)
    var rigs := model.find_children("*", "Skeleton3D", true, false)
    if rigs.size() != 1 or players.size() != 1:
        fail("Expected one imported skeleton and animation player.")
        return
    var rig: Skeleton3D = rigs[0]
    var player: AnimationPlayer = players[0]
    var hip := rig.find_bone("hips")
    var head := rig.find_bone("head")
    if hip < 0:
        hip = rig.find_bone("Skeleton_torso_joint_1")
        head = rig.find_bone("Skeleton_neck_joint_2")
    if hip < 0 or head < 0:
        fail("Expected KayKit Skeleton Minion or CesiumMan.")
        return
    var generated: Array[String] = []
    for key in player.get_animation_list():
        if key.begins_with("Strep"):
            generated.append(key)
    if generated.size() != 1:
        fail("Expected one generated Strep animation.")
        return
    var clip := player.get_animation(generated[0])
    if absf(clip.length - LENGTH) > 0.0001:
        fail("Expected five seconds of animation.")
        return
    var hip_keys := 0
    for track in clip.get_track_count():
        if clip.track_get_type(track) != Animation.TYPE_POSITION_3D:
            continue
        if clip.track_get_path(track).get_concatenated_subnames() == rig.get_bone_name(hip):
            hip_keys = clip.track_get_key_count(track)
    if hip_keys < 2:
        fail("Missing hip animation.")
        return
    var surfaces: Array[Surface] = []
    var vertices := 0
    for instance in model.find_children("*", "MeshInstance3D", true, false):
        if instance.skin == null or instance.get_node(instance.skeleton) != rig:
            fail("Every imported mesh must use the same skeleton.")
            return
        for i in instance.mesh.get_surface_count():
            var surface := Surface.new()
            if not surface.prepare(rig, instance.skin, instance.mesh.surface_get_arrays(i)):
                fail("Invalid or missing imported skin weights.")
                return
            surfaces.append(surface)
            vertices += surface.points.size()
    if vertices == 0:
        fail("Missing character geometry.")
        return
    var heights: Array[float] = []
    var hip_path: Array[Vector3] = []
    var hip_speed := 0.0
    var inversion_time = null
    var inversions := [0, 0, 0]
    player.play(generated[0])
    for frame in LENGTH * hz + 1:
        var seconds := float(frame) / hz
        player.seek(seconds, true)
        var world: Array[Transform3D] = []
        for bone in rig.get_bone_count():
            world.append(rig.global_transform * rig.get_bone_global_pose(bone))
        var lowest := INF
        for surface in surfaces:
            var y := surface.minimum_y(world)
            if not is_finite(y):
                fail("Invalid world-space skin sample.")
                return
            lowest = minf(lowest, y)
        heights.append(lowest)
        hip_path.append(world[hip].origin)
        if frame > 0:
            hip_speed = maxf(hip_speed, absf(hip_path[frame].y - hip_path[frame - 1].y) * hz)
        if world[head].origin.y < world[hip].origin.y:
            if inversion_time == null:
                inversion_time = seconds
            var part := 0 if frame < roll_start else (1 if frame < rise_start else 2)
            inversions[part] += 1
    var run := hip_path[roll_start] - hip_path[0]
    var result := {
        "engine": Engine.get_version_info()["string"], "file": args[0], "sha256": FileAccess.get_sha256(path),
        "clip": generated[0], "length_s": clip.length, "hz": hz, "bones": rig.get_bone_count(),
        "vertices": vertices, "surfaces": surfaces.size(), "hip_position_keys": hip_keys,
        "run_travel_m": Vector2(run.x, run.z).length(),
        "first_inversion_s": inversion_time, "inverted_samples_by_part": inversions,
        "recovery_rise_m": hip_path[-1].y - hip_path[rise_start].y,
        "peak_abs_hip_vertical_speed_m_s": hip_speed,
        "whole": window_stats(heights, 0, heights.size()),
        "run": window_stats(heights, 0, roll_start),
        "roll": window_stats(heights, roll_start, rise_start),
        "recovery": window_stats(heights, rise_start, heights.size())
    }
    print(JSON.stringify(result))
    result["minimum_y_by_sample_m"] = heights
    result["hip_positions_m"] = hip_path.map(func(v): return [v.x, v.y, v.z])
    var suffix := "-960hz-floor.json" if hz == 960 else "-floor.json"
    var output := FileAccess.open(path.get_basename() + suffix, FileAccess.WRITE)
    if output == null:
        fail("Cannot write the measurement report.")
        return
    output.store_string(JSON.stringify(result, "", true, true))
    output.close()
    quit(1 if require_clear and result.whole.below_floor_samples > 0 else 0)
