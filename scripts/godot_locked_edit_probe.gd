# Run inside an isolated Godot desktop project after importing the four study GLBs.
extends SceneTree

const LABELS = ["original", "edited", "prefix", "bridge"]
const BONES = 41
const SAMPLES = 201

func _initialize():
    call_deferred("probe")


func minimum_height(rig: Skeleton3D, meshes: Array) -> float:
    # Evaluate Godot's imported CPU vertex weights at a single inspected instant.
    var lowest := INF
    for instance in meshes:
        var skin: Skin = instance.skin
        var binds: Array[Transform3D] = []
        for j in skin.get_bind_count():
            var bone := skin.get_bind_bone(j)
            if not skin.get_bind_name(j).is_empty():
                bone = rig.find_bone(skin.get_bind_name(j))
            if bone < 0:
                return NAN
            binds.append(rig.global_transform * rig.get_bone_global_pose(bone) * skin.get_bind_pose(j))
        for surface in instance.mesh.get_surface_count():
            var arrays: Array = instance.mesh.surface_get_arrays(surface)
            var points: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
            var joints: PackedInt32Array = arrays[Mesh.ARRAY_BONES]
            var weights: PackedFloat32Array = arrays[Mesh.ARRAY_WEIGHTS]
            var influences := int(joints.size() / points.size())
            for v in points.size():
                var position := Vector3.ZERO
                for influence in influences:
                    var index := v * influences + influence
                    if weights[index] > 0.0:
                        position += weights[index] * (binds[joints[index]] * points[v])
                lowest = minf(lowest, position.y)
    return lowest


func probe():
    var results = {"godot": Engine.get_version_info()["string"]}
    var reference = []
    var bone_names = []
    for label in LABELS:
        var model = load("res://" + label + ".glb").instantiate()
        root.add_child(model)
        await process_frame
        var player: AnimationPlayer = model.find_children("*", "AnimationPlayer", true, false)[0]
        var rig: Skeleton3D = model.find_children("*", "Skeleton3D", true, false)[0]
        var meshes = model.find_children("*", "MeshInstance3D", true, false)
        var generated = []
        for key in player.get_animation_list():
            if key.begins_with("Strep"):
                generated.append(key)
        var names = []
        for bone in rig.get_bone_count():
            names.append(rig.get_bone_name(bone))
        if label == "original":
            bone_names = names
        if names.size() != BONES or names != bone_names or generated.size() != 1 or rig.find_bone("head") < 0:
            push_error("Expected the same KayKit skeleton with one Strep animation in each file.")
            quit(1)
            return
        if absf(player.get_animation(generated[0]).length - 5.0) > 0.0001:
            push_error("Expected the five-second development timeline.")
            quit(1)
            return
        player.play(generated[0])
        var peak = {"run": 0.0, "roll": 0.0, "recovery": 0.0}
        var lowest := INF
        for t in SAMPLES:
            player.seek(t / 40.0, true)
            if t == 115:
                lowest = minimum_height(rig, meshes)
            var part = "run" if t <= 80 else ("recovery" if t >= 140 else "roll")
            var frame: Array[Vector3] = []
            for j in BONES:
                var pos = (rig.global_transform * rig.get_bone_global_pose(j)).origin
                frame.append(pos)
                if label != "original":
                    peak[part] = maxf(peak[part], pos.distance_to(reference[t][j]))
            if label == "original":
                reference.append(frame)
        if not is_finite(lowest):
            push_error("Missing or invalid skin geometry.")
            quit(1)
            return
        results[label] = {"peak_position_change_m": peak, "minimum_y_at_2_875_s": lowest}
        model.queue_free()
        await process_frame
    print(JSON.stringify(results))
    var bridge = results.bridge.peak_position_change_m
    quit(0 if bridge.run == 0.0 and bridge.recovery == 0.0 and bridge.roll > 0.0 else 1)
