# Paired playback for the project produced by check_prompt_floor.py.
extends Control

# Both cameras follow the same horizontal point. World Y=0 never moves.
var rate: int
const MINT := Color("71e4cb")
const INK := Color("112c33")
const FADED := Color("b7cfd2")
const W := 562
const H := 468
const EYE := Vector3(-0.920505, 0.0, 0.390731)
const RIGHT := Vector3(EYE.z, 0.0, -EYE.x)

var data: Dictionary
var rig := ""
var models := ["male", "female"]
const NAMES := {"male": "Male mannequin", "female": "Female mannequin",
    "kaykit": "KayKit Skeleton", "cesium": "CesiumMan"}
const HIP_BONES := {"male": "pelvis", "female": "pelvis",
    "kaykit": "hips", "cesium": "Skeleton_torso_joint_1"}
var players: Array[AnimationPlayer] = []
var cameras: Array[Camera3D] = []
var views: Array[SubViewport] = []
var actors: Array[Node3D] = []
var stages: Array[Plot] = []
var overlays: Array[Plot] = []
var readings: Array[Label] = []
var tabs: Array[Button] = []
var skeleton: Skeleton3D
var hips: int
var timeline: HSlider
var timer: Label
var play_button: Button
var current := 0.0
var playing := false
var previous := -1
var worst := 0
var floor_px := 296.0
var scale_px := 126.0


class Plot extends Control:
    var overlay := false
    var floor_y := 296.0
    var ppu := 126.0
    var offset := 0.0
    var low := 0.0

    func _draw() -> void:
        var w := size.x
        var h := size.y
        var font := ThemeDB.fallback_font
        if not overlay:
            draw_rect(Rect2(0, 0, w, floor_y), Color("eff5f5"))
            draw_rect(Rect2(0, floor_y, w, h - floor_y), Color("f5e4d9"))
            for n in range(-3, 5):
                var y := floor_y - 0.5 * n * ppu
                if n == 0 or y < 12.0 or y > h - 9.0:
                    continue
                var c := Color("65848d") if n > 0 else Color("af775c")
                draw_line(Vector2(63,y), Vector2(w - 12,y), Color(c,0.15),1.0)
                draw_string(font, Vector2(11,y+5), "%.1f" % (n * 0.5), HORIZONTAL_ALIGNMENT_RIGHT, 34, 14,c)
            return
        draw_line(Vector2(63, floor_y), Vector2(w, floor_y), Color("355e64"), 2.0)
        draw_string(font, Vector2(10, floor_y + 5), "0 m", HORIZONTAL_ALIGNMENT_RIGHT, 35, 15, Color("244751"))
        for j in range(-14, 15):
            var x := w * 0.5 + j * ppu * 0.5 - offset
            if x > 62 and x < w - 5:
                draw_line(Vector2(x, floor_y - 4), Vector2(x, floor_y + 4), Color("587781"), 1.5)
        if low < -0.003:
            var y := floor_y - low * ppu
            var c := Color("ce5727")
            draw_dashed_line(Vector2(60,y),Vector2(w - 26,y),Color(c,0.65),1.4,4.0)
            draw_line(Vector2(w-26,floor_y),Vector2(w-26,y),c,2.0)
            for py in [floor_y, y]:
                draw_line(Vector2(w-32,py),Vector2(w-20,py),c,2.0)


func box(color: Color, radius: int = 9) -> StyleBoxFlat:
    var style := StyleBoxFlat.new()
    style.bg_color = color
    style.content_margin_top = 3.0
    style.content_margin_bottom = 3.0
    style.set_corner_radius_all(radius)
    return style


func place(node: Control, x: int, y: int, w: int, h: int) -> void:
    add_child(node)
    node.position = Vector2(x,y)
    node.size = Vector2(w,h)


func label(caption: String, x: int, y: int, w: int, h: int, px: int, color: Color, align := HORIZONTAL_ALIGNMENT_LEFT) -> Label:
    var node := Label.new()
    node.text = caption
    node.add_theme_color_override("font_color",color)
    node.add_theme_font_size_override("font_size",px)
    node.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
    node.horizontal_alignment = align
    place(node,x,y,w,h)
    return node


func paint(btn: Button, active: bool) -> void:
    btn.add_theme_stylebox_override("normal", box(MINT if active else Color("274750")))
    btn.add_theme_stylebox_override("hover",box(Color("93ebd7") if active else Color("365c65")))
    btn.add_theme_stylebox_override("pressed",box(Color("96d8cb") if active else Color("1f3c44")))
    for mode in ["font_color","font_hover_color","font_pressed_color"]:
        btn.add_theme_color_override(mode, INK if active else Color.WHITE)


func button(caption: String, x: int, y: int, w: int, action: Callable) -> Button:
    var node := Button.new()
    node.text = caption
    node.focus_mode = Control.FOCUS_NONE
    node.add_theme_font_size_override("font_size",18)
    node.pressed.connect(action)
    paint(node,false)
    place(node,x,y,w,46)
    return node


func stage(i: int) -> void:
    var x := 28 + i * 582
    var header := Panel.new()
    var white := box(Color.WHITE,12)
    white.corner_radius_bottom_left = 0
    white.corner_radius_bottom_right = 0
    header.add_theme_stylebox_override("panel",white)
    place(header,x,95,W,56)
    label("BEFORE" if i == 0 else "AFTER",x+19,95,130,56,19,INK)
    readings.append(label("",x+146,95,W-167,56,20,INK,HORIZONTAL_ALIGNMENT_RIGHT))
    var plot := Plot.new()
    stages.append(plot)
    place(plot,x,151,W,H)
    var holder := SubViewportContainer.new()
    place(holder,x,151,W,H)
    var view := SubViewport.new()
    view.size = Vector2i(W,H)
    view.own_world_3d = true
    view.transparent_bg = true
    view.msaa_3d = Viewport.MSAA_4X
    view.render_target_update_mode = SubViewport.UPDATE_ALWAYS
    holder.add_child(view)
    views.append(view)
    var cam := Camera3D.new()
    cam.projection = Camera3D.PROJECTION_ORTHOGONAL
    cam.environment = Environment.new()
    cam.environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
    cam.environment.ambient_light_color = Color("e9f1fb")
    cam.environment.ambient_light_energy = 0.39
    view.add_child(cam)
    cam.current = true
    cameras.append(cam)
    for k in 2:
        var light := DirectionalLight3D.new()
        light.light_color = Color("fff9e9") if k == 0 else Color("d3e4ff")
        light.light_energy = 0.67 if k == 0 else 0.35
        view.add_child(light)
        light.position = Vector3(-5,5,4) if k == 0 else Vector3(1,2,-3)
        light.look_at(Vector3.ZERO)
    var overlay := Plot.new()
    overlay.overlay = true
    overlays.append(overlay)
    place(overlay,x,151,W,H)


func _ready() -> void:
    data = JSON.parse_string(FileAccess.get_file_as_string("res://heights.json"))
    if data.has("kaykit-before"):
        models = ["kaykit", "cesium"]
    var first: Dictionary = data[models[0] + "-before"]
    rate = int(first.hz)
    var feet: bool = first.has("run_contact")
    label("Strep    /    Foot contact" if feet else "Strep    /    Floor contact",28,9,645,43,29,Color.WHITE)
    var subtitle := "Godot playback    ·    Foot height and slide during stance    ·    Floor at 0 m" if feet else "Godot playback    ·    Lowest point on the skin    ·    Floor at 0 m"
    label(subtitle,29,50,680,27,16,FADED)
    for i in models.size():
        tabs.append(button(NAMES[models[i]],758+i*212,23,202,select_actor.bind(models[i])))
    stage(0)
    stage(1)
    timeline = HSlider.new()
    timeline.max_value = 5 * rate
    timeline.step = 1
    timeline.focus_mode = Control.FOCUS_NONE
    timeline.add_theme_stylebox_override("slider",box(Color("4a666e"),4))
    timeline.add_theme_stylebox_override("grabber_area",box(MINT,4))
    timeline.add_theme_stylebox_override("grabber_area_highlight",box(MINT,4))
    timeline.drag_started.connect(set_playing.bind(false))
    timeline.value_changed.connect(scrub)
    place(timeline,28,661,1144,32)
    play_button = button("Play",28,714,125,toggle)
    paint(play_button,true)
    button("Restart",163,714,133,restart)
    button("Largest gap" if feet else "Worst dip",306,714,157,jump_to_dip)
    label("Space to play or pause     ·     ←  →  to step",478,714,451,46,16,FADED,HORIZONTAL_ALIGNMENT_CENTER)
    timer = label("",933,714,238,46,22,Color.WHITE,HORIZONTAL_ALIGNMENT_RIGHT)
    select_actor(models[0])


func select_actor(key: String) -> void:
    if key == rig:
        return
    var inspect := rig == "" or (not playing and int(round(current*rate)) == worst)
    rig = key
    for i in models.size():
        paint(tabs[i],rig == models[i])
    floor_px = {"kaykit": 296.0, "cesium": 334.0}.get(rig,409.0)
    scale_px = {"kaykit": 126.0, "cesium": 201.0}.get(rig,196.0)
    for actor in actors:
        actor.free()
    actors.clear()
    players.clear()
    for i in 2:
        var asset := rig + ("-before" if i == 0 else "-after")
        var path := "res://" + asset + ".glb"
        if FileAccess.get_sha256(path) != data[asset].sha256 or data[asset].hz != rate:
            push_error("Clip and measurements disagree for " + asset)
            get_tree().quit(1)
            return
        var scene := load(path) as PackedScene
        var actor := scene.instantiate() as Node3D
        views[i].add_child(actor)
        actors.append(actor)
        var player: AnimationPlayer = actor.find_children("*","AnimationPlayer",true,false)[0]
        player.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
        for clip in player.get_animation_list():
            if clip.begins_with("Strep"):
                player.play(clip)
                break
        players.append(player)
        if i == 0:
            skeleton = actor.find_children("*","Skeleton3D",true,false)[0]
            hips = skeleton.find_bone(HIP_BONES[rig])
            var heights: Array = data[asset].minimum_y_m
            worst = heights.find(heights.min())
            if data[asset].has("run_contact"):
                var contacts: Array = data[asset].run_contact
                var largest := -INF
                for step in contacts.size():
                    if contacts[step] != null and contacts[step].gap > largest:
                        largest = contacts[step].gap
                        worst = step
        cameras[i].size = H / scale_px
        for plot in [stages[i],overlays[i]]:
            plot.ppu = scale_px
            plot.floor_y = floor_px
            plot.queue_redraw()
    previous = -1
    show_frame(float(worst) / rate if inspect else current)


func show_frame(t: float) -> void:
    current = clampf(t,0.0,5.0)
    var frame := roundi(current * rate)
    if frame == previous:
        return
    previous = frame
    var time := float(frame) / rate
    timeline.set_value_no_signal(frame)
    timer.text = "%.3f s    /    5.000 s" % time
    for player in players:
        player.seek(time,true)
    var center := (skeleton.global_transform * skeleton.get_bone_global_pose(hips)).origin
    center.y = (floor_px - H * 0.5) / scale_px
    for i in 2:
        cameras[i].position = center + EYE * 9.0
        cameras[i].look_at(center)
        var name_key := rig + ("-before" if i == 0 else "-after")
        var low: float = data[name_key].minimum_y_m[frame]
        var gap := absf(low)
        var value := "%.3f m" % gap if gap >= 0.1 else "%.1f mm" % (1000.0 * gap)
        readings[i].text = value + (" below floor" if low < 0 else " above floor")
        readings[i].add_theme_color_override("font_color",Color("bf4216") if low < 0 else Color("007568"))
        var contacts: Array = data[name_key].get("run_contact", [])
        if frame < contacts.size() and contacts[frame] != null:
            var sample: Dictionary = contacts[frame]
            readings[i].text = "%s    %.1f mm    ·    %.1f cm/s" % [sample.side, sample.gap * 1000, sample.speed * 100]
            readings[i].add_theme_color_override("font_color",Color("bf4216") if sample.gap > .03 else Color("007568"))
        overlays[i].low = low
        overlays[i].offset = fposmod(center.dot(RIGHT),1.0) * scale_px
        overlays[i].queue_redraw()
    queue_redraw()


func _draw() -> void:
    var starts := [0.0,2.0,3.5,5.0]
    var names := ["Run    ·    2 s","Roll    ·    1.5 s","Get up    ·    1.5 s"]
    for i in 3:
        var x: float = 35.0 + starts[i] * 226.0
        var w: float = (starts[i+1] - starts[i]) * 226.0
        var active: bool = current >= starts[i] and (current < starts[i+1] or i == 2)
        draw_string(ThemeDB.fallback_font,Vector2(x,652),names[i],HORIZONTAL_ALIGNMENT_CENTER,w,18,MINT if active else FADED)
        if i > 0:
            draw_line(Vector2(x,637),Vector2(x,658),Color("577279"),1.5)


func set_playing(value: bool) -> void:
    playing = value
    play_button.text = "Pause" if playing else "Play"


func toggle() -> void:
    if not playing and current >= 5.0:
        show_frame(0.0)
    set_playing(not playing)


func restart() -> void:
    show_frame(0.0)
    set_playing(true)


func scrub(value: float) -> void:
    set_playing(false)
    show_frame(value / rate)


func jump_to_dip() -> void:
    scrub(worst)


func _process(delta: float) -> void:
    if playing:
        show_frame(fmod(current + delta,5.0))


func _unhandled_key_input(event: InputEvent) -> void:
    if event.is_pressed():
        match event.keycode:
            KEY_SPACE:
                if not event.is_echo():
                    toggle()
            KEY_LEFT:
                scrub(previous - rate / 120.0)
            KEY_RIGHT:
                scrub(previous + rate / 120.0)
