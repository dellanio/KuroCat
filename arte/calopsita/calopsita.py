"""Calopsita lutino (toda amarelinha) chibi com mãos fofinhas — gera .blend, .glb e render de prévia.
Uso: blender -b -P calopsita.py -- <pasta_saida>
"""
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

out = Path(sys.argv[sys.argv.index("--") + 1]) if "--" in sys.argv else Path.cwd()
out.mkdir(parents=True, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


def mat(name, rgb, rough=0.6, sss=0.0, emit=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    if "Subsurface Weight" in b.inputs:
        b.inputs["Subsurface Weight"].default_value = sss
    if emit and "Emission Strength" in b.inputs:
        b.inputs["Emission Color"].default_value = (*rgb, 1)
        b.inputs["Emission Strength"].default_value = emit
    return m


M = {
    "cinza": mat("Pena lutino", (1.0, 0.66, 0.10), 0.85, 0.08),
    "amarelo": mat("Pena amarela", (1.0, 0.56, 0.02), 0.8, 0.08),
    "creme": mat("Pena creme", (1.0, 0.80, 0.32), 0.85, 0.08),
    "laranja": mat("Bochecha laranja", (1.0, 0.32, 0.04), 0.7, 0.05),
    "branco": mat("Pena marfim", (1.0, 0.86, 0.48), 0.85, 0.05),
    "bico": mat("Bico", (0.98, 0.78, 0.70), 0.35),
    "olho": mat("Olho rubi", (0.30, 0.01, 0.03), 0.08),
    "brilho": mat("Brilho do olho", (1, 1, 1), 0.1, emit=3.0),
    "rosa": mat("Almofadinha", (1.0, 0.55, 0.62), 0.6, 0.15),
    "pe": mat("Pezinho", (1.0, 0.70, 0.68), 0.5),
}

parts = []


def sphere(name, loc, scale, m, seg=48, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=seg, ring_count=seg // 2, location=loc, rotation=rot)
    o = bpy.context.active_object
    o.name = name
    o.scale = scale
    o.data.materials.append(m)
    bpy.ops.object.shade_smooth()
    parts.append(o)
    return o


def cone(name, loc, r1, r2, depth, m, rot):
    bpy.ops.mesh.primitive_cone_add(vertices=32, radius1=r1, radius2=r2, depth=depth, location=loc, rotation=rot)
    o = bpy.context.active_object
    o.name = name
    o.data.materials.append(m)
    bpy.ops.object.shade_smooth()
    parts.append(o)
    return o


def mirror(fn, *args, **kw):
    """Cria a peça no lado +X e o espelho em -X."""
    a = fn(*args, **kw)
    b = a.copy()
    b.data = a.data.copy()
    b.location.x *= -1
    b.rotation_euler.y *= -1
    b.rotation_euler.z *= -1
    b.name = a.name + ".E"
    bpy.context.collection.objects.link(b)
    parts.append(b)
    return a, b


# --- corpo e barriga ---
sphere("Corpo", (0, 0, 0.95), (0.62, 0.55, 0.72), M["cinza"])
sphere("Barriga", (0, -0.28, 0.85), (0.46, 0.32, 0.55), M["creme"])

# --- cabeça grande (chibi) ---
sphere("Cabeca", (0, -0.05, 1.88), (0.62, 0.58, 0.58), M["amarelo"])
mirror(sphere, "Bochecha", (0.38, -0.42, 1.80), (0.16, 0.06, 0.14), M["laranja"], rot=(0, 0, math.radians(-25)))

# olhos grandes e brilhantes
mirror(sphere, "Olho", (0.24, -0.52, 2.02), (0.12, 0.08, 0.15), M["olho"])
mirror(sphere, "Brilho", (0.27, -0.595, 2.08), (0.04, 0.02, 0.045), M["brilho"], seg=24)
mirror(sphere, "BrilhoMenor", (0.20, -0.60, 1.96), (0.018, 0.01, 0.02), M["brilho"], seg=16)

# bico curvinho
sphere("Bico", (0, -0.62, 1.86), (0.11, 0.12, 0.10), M["bico"])
cone("PontaBico", (0, -0.70, 1.80), 0.07, 0.0, 0.14, M["bico"], (math.radians(-150), 0, 0))

# --- topete (crista): penas grossas, curvadas para trás com a ponta voltando ---
def pena(name, base, comp, raio, incl, lado, m, curva=80, n=64):
    """Pena = cadeia de esferas afinando ao longo de um arco que curva para trás."""
    pos = Vector(base)
    passo = comp / n
    for k in range(n):
        t = k / (n - 1)
        ang = math.radians(incl + curva * t ** 1.4)
        d = Vector((lado * 0.6, math.sin(ang), math.cos(ang))).normalized()
        r = raio * (1 - 0.82 * t)
        sphere(f"{name}_{k}", pos.copy(), (r, r, r), m, seg=12)
        pos += d * passo


for i, (incl, comp, x, r) in enumerate([(-5, 0.95, 0.0, 0.10), (15, 0.80, 0.08, 0.09), (15, 0.80, -0.08, 0.09), (35, 0.62, 0.0, 0.085)]):
    pena(f"Topete{i}", Vector((x, -0.22 + 0.09 * i, 2.36)), comp, r, incl, x, M["amarelo"])

# --- asas com faixa branca ---
mirror(sphere, "Asa", (0.55, 0.08, 1.0), (0.16, 0.38, 0.55), M["cinza"], rot=(math.radians(15), math.radians(-10), 0))
mirror(sphere, "FaixaAsa", (0.66, 0.0, 1.05), (0.05, 0.22, 0.28), M["branco"], rot=(math.radians(15), math.radians(-10), 0))

# --- cauda longa, presa nas costas ---
for i, x in enumerate((-0.12, 0.0, 0.12)):
    d = Vector((x * 1.5, 0.80, -0.45)).normalized()
    base = Vector((x, 0.45, 0.62))
    o = cone(f"Cauda{i}", base + d * 0.45, 0.13, 0.03, 0.9, M["cinza"], (0, 0, 0))
    o.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    o.scale = (1.0, 0.45, 1.0)

# --- mãos fofinhas (luvinhas com dedinhos e almofadas cor-de-rosa) ---
def mao(lado):
    s = 1 if lado > 0 else -1
    base = Vector((0.42 * s, -0.48, 1.18))
    palma = sphere(f"Mao{'D' if s > 0 else 'E'}", base, (0.17, 0.15, 0.16), M["creme"])
    for k, dx in enumerate((-0.09, 0.0, 0.09)):
        sphere(f"Dedo{k}{'D' if s > 0 else 'E'}", base + Vector((dx * s, -0.06, 0.13 - abs(dx) * 0.4)), (0.065, 0.065, 0.07), M["creme"], seg=24)
    sphere(f"Almofada{'D' if s > 0 else 'E'}", base + Vector((0, -0.145, -0.01)), (0.08, 0.025, 0.07), M["rosa"], seg=24)
    for k, dx in enumerate((-0.07, 0.0, 0.07)):
        sphere(f"Feijao{k}{'D' if s > 0 else 'E'}", base + Vector((dx * s, -0.125, 0.11 - abs(dx) * 0.4)), (0.028, 0.012, 0.028), M["rosa"], seg=16)
    # bracinho ligando ao corpo
    sphere(f"Braco{'D' if s > 0 else 'E'}", base + Vector((0.12 * s, 0.14, 0.02)), (0.12, 0.16, 0.12), M["cinza"], seg=32)


mao(1)
mao(-1)

# --- pezinhos ---
for s in (1, -1):
    for k, ang in enumerate((-25, 0, 25)):
        o = sphere(f"Pe{k}{s}", (0.2 * s + math.sin(math.radians(ang)) * 0.08, -0.28 - math.cos(math.radians(ang)) * 0.12, 0.24),
                   (0.055, 0.17, 0.05), M["pe"], seg=16, rot=(0, 0, math.radians(ang)))

# junta tudo num objeto com subdivisão suave
for o in parts:
    m = o.modifiers.new("Suave", "SUBSURF")
    m.levels = 1
    m.render_levels = 2
bpy.ops.object.select_all(action="DESELECT")
for o in parts:
    o.select_set(True)
bpy.context.view_layer.objects.active = parts[0]
bpy.ops.object.convert(target="MESH")
bpy.ops.object.join()
bird = bpy.context.active_object
bird.name = "Calopsita"

# --- palco, luz e câmera ---
bpy.ops.mesh.primitive_plane_add(size=12, location=(0, 0, 0.2))
chao = bpy.context.active_object
chao.data.materials.append(mat("Chao", (0.08, 0.05, 0.16), 0.9))

world = bpy.data.worlds.new("Mundo")
scene.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.05, 0.03, 0.12, 1)
world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.6

for name, loc, energy, color in [("Chave", (2.5, -3.5, 4.5), 650, (1, 0.95, 0.9)),
                                 ("Preenchimento", (-3, -2.5, 2.5), 300, (1.0, 0.95, 0.85)),
                                 ("Contorno", (0, 3.5, 3.5), 450, (0.85, 0.7, 1.0))]:
    bpy.ops.object.light_add(type="AREA", location=loc)
    L = bpy.context.active_object
    L.name = name
    L.data.energy = energy
    L.data.color = color
    L.data.size = 3
    L.rotation_euler = (Vector((0, 0, 1.3)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()

bpy.ops.object.camera_add(location=(1.6, -5.2, 2.0))
cam = bpy.context.active_object
cam.data.lens = 50
cam.rotation_euler = (Vector((0, 0, 1.35)) - cam.location).to_track_quat("-Z", "Y").to_euler()
scene.camera = cam

for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
    try:
        scene.render.engine = eng
        break
    except TypeError:
        pass
scene.render.resolution_x = 1080
scene.render.resolution_y = 1080
scene.render.film_transparent = False
scene.view_settings.view_transform = "Standard" if "AgX" in [i.identifier for i in scene.view_settings.bl_rna.properties["view_transform"].enum_items] else "Filmic"

scene.render.filepath = str(out / "calopsita_preview.png")
bpy.ops.render.render(write_still=True)

# vista 3/4 traseira para conferir cauda/topete
cam.location = (-3.8, 2.8, 2.6)
cam.rotation_euler = (Vector((0, 0, 1.35)) - cam.location).to_track_quat("-Z", "Y").to_euler()
scene.render.filepath = str(out / "calopsita_costas.png")
bpy.ops.render.render(write_still=True)
cam.location = (1.6, -5.2, 2.0)
cam.rotation_euler = (Vector((0, 0, 1.35)) - cam.location).to_track_quat("-Z", "Y").to_euler()

bpy.ops.wm.save_as_mainfile(filepath=str(out / "calopsita.blend"))
bpy.ops.object.select_all(action="DESELECT")
bird.select_set(True)
bpy.ops.export_scene.gltf(filepath=str(out / "calopsita.glb"), use_selection=True, export_apply=True)
print("OK", out)
