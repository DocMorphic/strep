# Render Strep mannequin exports at their original speed in Godot 4 (Forward+).
# Import GLBs alongside this script with the optimizer disabled at each clip's FPS.
# Use a graphical session. Pass a new directory for the numbered output PNGs.
# godot --script res://godot_motion_review.gd -- --frames /tmp/frames male.glb female.glb
# Add --compare and supply pairs of paths (before.glb after.glb) for split screen.
# --sample renders selected poses for checking the run, roll and recovery.
extends SceneTree

const FPS := 60
const SAMPLES := [0.35, 1.65, 2.0, 2.25, 2.50, 2.75, 3.0, 3.25, 3.50, 4.65]
const CONTACTS := {
    "pelvis": 0.21, "spine_03": 0.23, "Head": 0.16,
    "calf_l": 0.11, "calf_r": 0.11, "foot_l": 0.10, "foot_r": 0.10,
    "ball_l": 0.09, "ball_r": 0.09, "hand_l": 0.10, "hand_r": 0.10,
    "lowerarm_l": 0.10, "lowerarm_r": 0.10,
}

# The receiving plane is at world Y=0. The shader adds metre marks and
# approximate ambient occlusion around low joints, independent of cast shadows.
const GROUND := """
shader_type spatial;
render_mode cull_back, specular_disabled;
uniform vec4 contacts[%d];
uniform vec3 surface : source_color = vec3(0.22, 0.279, 0.316);
uniform vec3 haze : source_color = vec3(0.088, 0.134, 0.178);
varying vec3 world;
varying vec2 lane;
void vertex() {
    world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
    lane = VERTEX.xz;
}
void fragment() {
    float d = abs(fract(lane.x + 0.5) - 0.5);
    float edge = abs(abs(lane.y) - 1.03);
    float major = 1.0 - smoothstep(0.007, 0.013 + fwidth(lane.x), d);
    float minor = 1.0 - smoothstep(0.003, 0.006 + fwidth(lane.x),
        abs(fract(lane.x * 4.0 + 0.5) - 0.5) * 0.25);
    float ticks = major * (1.0 - smoothstep(0.090, 0.105, edge))
        + minor * (1.0 - smoothstep(0.035, 0.05, edge));
    float line = 1.0 - smoothstep(0.001, 0.006 + fwidth(lane.y), edge);
    float seam = 1.0 - smoothstep(0.001, 0.004 + fwidth(lane.x), d);
    float shade = 0.0;
    for (int i=0; i<%d; i++) {
        vec3 delta = (world - contacts[i].xyz) / contacts[i].w;
        float r2 = dot(delta, delta);
        shade += 1.55 * exp(-r2 * 1.2) + 0.31 * exp(-r2 * 0.12);
    }
    float fade = smoothstep(0.35, 18.0, -lane.y);
    ALBEDO = surface * (1.0 + ticks * 0.68 + line * 0.40 - seam * 0.08)
        * exp(-shade) * (1.0 - fade);
    EMISSION = haze * fade;
}
"""


class Shot:
    var player: AnimationPlayer
    var skeleton: Skeleton3D
    var camera: Camera3D
    var material := ShaderMaterial.new()
    var path := PackedVector3Array()
    var right: Vector3
    var eye: Vector3
    var frame_count: int

    func bone(name: String) -> Vector3:
        var index := skeleton.find_bone(name)
        return skeleton.global_transform * skeleton.get_bone_global_pose(index).origin

    func light(view: SubViewport, direction: Vector3, color: Color, energy: float, key := false) -> void:
        var lamp := DirectionalLight3D.new()
        view.add_child(lamp)
        lamp.look_at(-direction)
        lamp.light_color = color
        lamp.light_energy = energy
        lamp.shadow_enabled = key
        lamp.directional_shadow_mode = DirectionalLight3D.SHADOW_ORTHOGONAL
        lamp.directional_shadow_max_distance = 12.0
        lamp.shadow_blur = 3.6
        lamp.shadow_normal_bias = 0.85
        lamp.shadow_bias = 0.06

    func setup(view: SubViewport, file: String) -> bool:
        var scene := load("res://" + file.trim_prefix("res://")) as PackedScene
        if not scene:
            return false
        var actor := scene.instantiate()
        view.add_child(actor)
        var players := actor.find_children("*", "AnimationPlayer", true, false)
        var rigs := actor.find_children("*", "Skeleton3D", true, false)
        if players.size() != 1 or rigs.size() != 1:
            return false
        player = players[0]
        skeleton = rigs[0]
        for name in CONTACTS:
            if skeleton.find_bone(name) < 0:
                return false
        player.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
        for clip in player.get_animation_list():
            if clip.begins_with("Strep"):
                player.play(clip)
                break
        if not player.is_playing():
            return false
        frame_count = roundi(player.current_animation_length * FPS)
        if frame_count < 2:
            return false

        # Track the body's horizontal centre, with a fixed lens and camera height.
        for f in frame_count:
            player.seek(float(f) / FPS, true)
            var focus := bone("pelvis") * 0.65 + bone("spine_03") * 0.35
            focus.y = 0.9
            path.append(focus)
        right = (path[mini(FPS, frame_count - 1)] - path[0]).normalized()
        if right.is_zero_approx():
            right = Vector3.RIGHT
        eye = right.cross(Vector3.UP)

        var clay := StandardMaterial3D.new()
        clay.albedo_color = Color("bdbebf")
        clay.roughness = 0.73
        for mesh in actor.find_children("*", "MeshInstance3D", true, false):
            mesh.material_override = clay

        var floor_mesh := PlaneMesh.new()
        floor_mesh.size = Vector2(100.0, 100.0)
        var ground := MeshInstance3D.new()
        ground.mesh = floor_mesh
        ground.basis = Basis(right, Vector3.UP, eye)
        ground.position = path[0] * Vector3(1, 0, 1)
        material.shader = Shader.new()
        material.shader.code = GROUND % [CONTACTS.size(), CONTACTS.size()]
        ground.material_override = material
        view.add_child(ground)

        camera = Camera3D.new()
        camera.fov = 18.0
        camera.environment = Environment.new()
        camera.environment.background_mode = Environment.BG_COLOR
        camera.environment.background_color = Color("16222d")
        camera.environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
        camera.environment.ambient_light_color = Color("aec3db")
        camera.environment.ambient_light_energy = 0.41
        camera.environment.ssao_enabled = true
        camera.environment.ssao_radius = 0.21
        camera.environment.ssao_intensity = 2.5
        camera.environment.ssao_light_affect = 0.76
        view.add_child(camera)
        light(view, Vector3.UP * 1.53 + eye * 1.03 + right * 1.25, Color("fff6ed"), 1.35, true)
        light(view, Vector3.UP * 0.61 - eye * 1.9 - right * 1.25, Color("bddefa"), 1.62)
        light(view, eye - right, Color("9bbee6"), 0.27)
        return true

    func pose(f: int) -> void:
        player.seek(float(f) / FPS, true)
        var contacts := PackedVector4Array()
        for name in CONTACTS:
            var p := bone(name)
            contacts.append(Vector4(p.x, p.y, p.z, CONTACTS[name]))
        material.set_shader_parameter("contacts", contacts)

        # Smooth only the camera over half a second, leading the runner by 50 ms.
        var centre := Vector3.ZERO
        var total := 0.0
        for offset in range(-15, 16):
            var weight := 1.0 + cos(PI * offset / 16.0)
            centre += path[clampi(f + 3 + offset, 0, frame_count - 1)] * weight
            total += weight
        centre /= total
        camera.position = centre + (eye + right * 0.31 + Vector3.UP * 0.163).normalized() * 7.6
        camera.look_at(centre)


func _initialize() -> void:
    call_deferred("record")


func panel(index: int, columns: int) -> SubViewport:
    var container := SubViewportContainer.new()
    root.add_child(container)
    container.position.x = float(index) * root.size.x / columns
    var view := SubViewport.new()
    view.own_world_3d = true
    view.msaa_3d = Viewport.MSAA_4X
    view.size = Vector2i(root.size.x / columns, root.size.y)
    container.add_child(view)
    if columns > 1:
        var label := Label.new()
        root.add_child(label)
        label.text = ["BEFORE", "AFTER"][index]
        label.add_theme_font_size_override("font_size", roundi(view.size.y * 0.025))
        label.modulate = Color("c1cfd8")
        label.position = container.position + Vector2.ONE * view.size.y * 0.04
        if index > 0:
            var divider := ColorRect.new()
            root.add_child(divider)
            divider.color = Color("10171e")
            divider.position = container.position
            divider.size = Vector2(2, view.size.y)
    return view


func record() -> void:
    if DisplayServer.get_name() == "headless":
        push_error("Use a graphical Godot process for the review render.")
        quit(1)
        return
    var args := Array(OS.get_cmdline_user_args())
    var sample := args.has("--sample")
    var columns := 2 if args.has("--compare") else 1
    args.erase("--sample")
    args.erase("--compare")
    if args.size() < 3 or args[0] != "--frames" or (args.size() - 2) % columns != 0:
        push_error("Expected --frames output_dir [--compare] [--sample] and one GLB per panel.")
        quit(1)
        return
    var target: String = args[1]
    if DirAccess.make_dir_recursive_absolute(target) != OK:
        push_error("Unable to create the frame directory " + target)
        quit(1)
        return
    var count := 0
    for first in range(2, args.size(), columns):
        var shots: Array[Shot] = []
        for i in columns:
            var shot := Shot.new()
            if not shot.setup(panel(i, columns), args[first + i]):
                push_error("Expected a Strep mannequin clip in " + str(args[first + i]))
                quit(1)
                return
            if i > 0 and shot.frame_count != shots[0].frame_count:
                push_error("Duration mismatch in comparison.")
                quit(1)
                return
            shots.append(shot)
        var length := shots[0].frame_count
        print("Recording ", args.slice(first, first + columns), " (", length, " frames)")
        var frames := SAMPLES.size() if sample else length
        var pending: Array[Thread] = []
        for f in frames:
            var index := mini(roundi(SAMPLES[f] * FPS), length - 1) if sample else f
            for shot in shots:
                shot.pose(index)
            # Let the skinned mesh's culling bounds catch up after large seeks.
            var draws := 2 if sample else 1
            for pass_index in (4 if f == 0 else draws):
                await process_frame
                await RenderingServer.frame_post_draw
            # Compress independent snapshots while Godot renders the next pose.
            # Join in small batches to bound memory even for long sequences.
            var image := root.get_texture().get_image()
            var output := target.path_join("%04d.png" % count)
            var worker := Thread.new()
            var failed := worker.start(image.save_png.bind(output)) != OK
            if not failed:
                pending.append(worker)
            if failed or pending.size() == 4 or f == frames - 1:
                for job in pending:
                    if job.wait_to_finish() != OK:
                        failed = true
                pending.clear()
                if failed:
                    push_error("Unable to write frames to " + target)
                    quit(1)
                    return
            count += 1
        for node in root.get_children():
            node.queue_free()
        await process_frame
    print("Capture complete (", count, " frames at ", FPS, " fps)")
    quit(0)
