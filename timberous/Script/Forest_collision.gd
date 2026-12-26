extends Node3D

const TRUNK_RADIUS := 0.3      
const TRUNK_HEIGHT := 5.0      
const NAME_FILTER := "tree"    


func _ready() -> void:
	var count := 0
	var seen := {}
	for node in find_children("*", "MeshInstance3D", true, false):
		var mi := node as MeshInstance3D
		var mesh_name := ""
		if mi.mesh != null:
			mesh_name = mi.mesh.resource_name
		seen[mesh_name] = true
		if _is_tree(mi, mesh_name) and not mi.has_node("TrunkCol"):
			_add_trunk(mi)
			count += 1
	print("Pohon diberi collision: ", count, " | nama mesh yang ditemukan: ", seen.keys())


func _is_tree(mi: MeshInstance3D, mesh_name: String) -> bool:
	return NAME_FILTER in mesh_name.to_lower() or NAME_FILTER in str(mi.name).to_lower()


func _add_trunk(mi: MeshInstance3D) -> void:
	var cyl := CylinderShape3D.new()
	cyl.radius = TRUNK_RADIUS
	cyl.height = TRUNK_HEIGHT

	var shape := CollisionShape3D.new()
	shape.shape = cyl

	shape.transform = Transform3D(Basis(Vector3.RIGHT, -PI / 2.0), Vector3(0, 0, -TRUNK_HEIGHT / 2.0))

	var body := StaticBody3D.new()
	body.name = "TrunkCol"
	body.add_child(shape)
	mi.add_child(body)
