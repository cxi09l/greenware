@tool
class_name GreenwareRoles
extends Resource
## A project's own materials for Greenware's roles (M1-12): one resource, at res://greenware_roles.tres.

## A role's name, as the asset's program says it ("bark"), or "leaf_TwoSided" for a role drawn from both sides, and the
## material every Greenware asset draws it with. (Resource, not Material: where a material's file is gone Godot puts a
## plain Resource in its place, and would drop every entry of a list typed more narrowly.)
@export var materials: Dictionary[String, Resource] = {}
