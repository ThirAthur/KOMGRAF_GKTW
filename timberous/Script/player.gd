extends CharacterBody3D

@export var stand_height := 1.8
@export var crouch_height := 1.0
@export var crouch_speed_mult := 0.5

const SPEED = 5.0
const JUMP_VELOCITY = 4.5

@onready var camera: Camera3D = $Head/Camera3D
@onready var collision: CollisionShape3D = $CollisionShape3D
@onready var head: Node3D = $Head
@onready var ceiling_check: RayCast3D = $CeilingCheck

var look_dir: Vector2
var camera_sens = 50
var capMouse = false

var is_crouching := false
var noise_radius := 0.0   


func _ready() -> void:
	add_to_group("player") 


func _physics_process(delta: float) -> void:
	_update_crouch(delta)

	if not is_on_floor():
		velocity += get_gravity() * delta

	if Input.is_action_just_pressed("jump") and is_on_floor() and not is_crouching:
		velocity.y = JUMP_VELOCITY

	var speed := SPEED * (crouch_speed_mult if is_crouching else 1.0)
	var input_dir := Input.get_vector("left", "right", "forward", "backward")
	var direction := (transform.basis * Vector3(input_dir.x, 0, input_dir.y)).normalized()
	if direction:
		velocity.x = direction.x * speed
		velocity.z = direction.z * speed
	else:
		velocity.x = move_toward(velocity.x, 0, speed)
		velocity.z = move_toward(velocity.z, 0, speed)

	if Input.is_action_just_pressed("pause"):
		capMouse = !capMouse
		if capMouse:
			Input.set_mouse_mode(Input.MOUSE_MODE_CAPTURED)
		else:
			Input.set_mouse_mode(Input.MOUSE_MODE_VISIBLE)

	_rotate_camera(delta)
	move_and_slide()
	_update_noise()


func _update_crouch(delta: float) -> void:
	var want_crouch := Input.is_action_pressed("crouch")
	if is_crouching and not want_crouch and ceiling_check.is_colliding():
		want_crouch = true
	is_crouching = want_crouch

	var target_height := crouch_height if is_crouching else stand_height
	var shape := collision.shape as CapsuleShape3D
	shape.height = lerpf(shape.height, target_height, 10.0 * delta)
	collision.position.y = shape.height / 2.0
	head.position.y = lerpf(head.position.y, shape.height - 0.2, 10.0 * delta)


func _update_noise() -> void:
	var moving := Vector2(velocity.x, velocity.z).length() > 0.1
	if not moving:
		noise_radius = 0.0
	elif is_crouching:
		noise_radius = 1.5
	else:
		noise_radius = 4.0


func _input(event: InputEvent):
	if event is InputEventMouseMotion:
		look_dir = event.relative * 0.01


func _rotate_camera(delta: float, sens_mod: float = 1.0):
	var input = Input.get_vector("ui_left", "ui_right", "ui_up", "ui_down")
	look_dir += input
	rotation.y -= look_dir.x * camera_sens * delta
	camera.rotation.x = clamp(camera.rotation.x - look_dir.y * camera_sens * sens_mod * delta, -1.5, 1.5)
	look_dir = Vector2.ZERO
