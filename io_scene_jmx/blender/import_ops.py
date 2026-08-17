"""Importadores: construyen datos de Blender desde los objetos de formats/*.

Convenciones de round-trip:
  - Cada objeto importado guarda en custom props la ruta del archivo origen
    ("jmx_source") y los campos que Blender no representa (flags, unknowns).
  - Al exportar, si existe "jmx_source" se relee el archivo original como
    plantilla y solo se reemplaza lo editable (geometría, pesos, etc.),
    preservando las secciones crudas (cloth, navmesh, bbox...).
"""

import os

import bpy
from mathutils import Matrix, Vector

from ..formats import bms, bmt, bsk, ban, ddj, eff
from . import coords


# ---------------------------------------------------------------- utilidades

def _resolve(data_root: str, rel_path: str) -> str:
    """Resuelve una ruta interna del pk2 contra la carpeta Data extraída."""
    rel = rel_path.replace("\\", os.sep).replace("/", os.sep).lstrip(os.sep)
    return os.path.join(data_root, rel) if data_root else rel


def _read(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()


def iter_fcurves(action):
    """Itera los fcurves de una Action en cualquier Blender.

    En Blender <=4.x existe action.fcurves; en 5.x las acciones son por
    capas (slotted) y los fcurves viven en los channelbags de cada strip.
    """
    if hasattr(action, "fcurves"):
        yield from action.fcurves
        return
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                yield from bag.fcurves


# ---------------------------------------------------------------------- DDJ

def import_ddj(filepath: str):
    """Carga un .ddj como imagen de Blender (vía DDS temporal junto al ddj)."""
    d = ddj.read(_read(filepath))
    dds_path = os.path.splitext(filepath)[0] + ".dds"
    if not os.path.exists(dds_path):
        with open(dds_path, "wb") as f:
            f.write(d.dds_data)
    img = bpy.data.images.load(dds_path, check_existing=True)
    img["jmx_source"] = filepath
    img["jmx_texture_type"] = d.texture_type
    return img


# ---------------------------------------------------------------------- BMT

def _resolve_texture(tex_ref: str, is_absolute: bool, bmt_path: str,
                     data_root: str) -> str:
    """Resuelve la ruta de una textura de un .bmt probando en orden:
      1) si is_absolute (ruta estilo pk2), contra el Data root;
      2) relativa a la carpeta del propio .bmt (convención SRO habitual,
         p.ej. diffuse_map = "flame_captain.ddj");
      3) relativa al Data root de todas formas (por si el flag viene mal).
    Devuelve la primera que exista, o "" si ninguna.
    """
    candidates = []
    if is_absolute:
        candidates.append(_resolve(data_root, tex_ref))
    candidates.append(os.path.join(os.path.dirname(bmt_path),
                                   tex_ref.replace("\\", os.sep)))
    if not is_absolute and data_root:
        candidates.append(_resolve(data_root, tex_ref))
    for c in candidates:
        if c and os.path.exists(c):
            return c
    return ""


def import_bmt(filepath: str, data_root: str = ""):
    """Crea materiales de Blender desde un .bmt. Devuelve {nombre: material}."""
    b = bmt.read(_read(filepath))
    result = {}
    for m in b.materials:
        mat = bpy.data.materials.new(m.name)
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if bsdf:
            bsdf.inputs["Base Color"].default_value = m.diffuse

        # Textura difusa (.ddj)
        if m.diffuse_map:
            tex_path = _resolve_texture(m.diffuse_map, m.dm_is_absolute,
                                        filepath, data_root)
            if tex_path:
                img = import_ddj(tex_path)
                tex_node = mat.node_tree.nodes.new("ShaderNodeTexImage")
                tex_node.image = img
                if bsdf:
                    mat.node_tree.links.new(
                        tex_node.outputs["Color"], bsdf.inputs["Base Color"])
            else:
                print(f"[JMX] textura no encontrada para '{m.name}': "
                      f"{m.diffuse_map}")

        # Datos no representables en Blender -> custom props (round-trip)
        mat["jmx_source"] = filepath
        mat["jmx_flag"] = m.flag
        mat["jmx_ambient"] = list(m.ambient)
        mat["jmx_specular"] = list(m.specular)
        mat["jmx_emissive"] = list(m.emissive)
        mat["jmx_diffuse_map"] = m.diffuse_map
        mat["jmx_normal_map"] = m.normal_map
        result[m.name] = mat
    return result


# ---------------------------------------------------------------------- BMS

def import_bms(filepath: str, materials: dict = None, collection=None):
    """Importa una malla .bms como objeto de Blender."""
    m = bms.read(_read(filepath))

    verts = [coords.pos_to_blender(v.position) for v in m.vertices]
    faces = [coords.flip_face(f) for f in m.faces]

    mesh = bpy.data.meshes.new(m.name or os.path.basename(filepath))
    mesh.from_pydata(verts, [], faces)
    mesh.validate()

    # Normales personalizadas
    normals = [coords.pos_to_blender(v.normal) for v in m.vertices]
    try:
        mesh.normals_split_custom_set_from_vertices(normals)
    except AttributeError:
        pass  # API vieja/nueva de Blender; las normales se recalculan

    # UVs (V invertida: DirectX usa origen arriba-izquierda, Blender abajo)
    uv_layer = mesh.uv_layers.new(name="UVMap")
    for loop in mesh.loops:
        u, v = m.vertices[loop.vertex_index].uv
        uv_layer.data[loop.index].uv = (u, 1.0 - v)
    if m.vertex_flag & bms.VF_LIGHTMAP_UV:
        uv2 = mesh.uv_layers.new(name="Lightmap")
        for loop in mesh.loops:
            u, v = m.vertices[loop.vertex_index].uv_lightmap
            uv2.data[loop.index].uv = (u, 1.0 - v)

    obj = bpy.data.objects.new(mesh.name, mesh)
    (collection or bpy.context.collection).objects.link(obj)

    # Skinning -> vertex groups con nombre de hueso
    if m.bone_names:
        groups = [obj.vertex_groups.new(name=n) for n in m.bone_names]
        for vi, (b1, w1, b2, w2) in enumerate(m.skin):
            if w1:
                groups[b1].add([vi], w1 / 0xFFFF, "REPLACE")
            if w2 and b2 < len(groups):
                groups[b2].add([vi], w2 / 0xFFFF, "REPLACE")

    # Material
    if materials and m.material in materials:
        mesh.materials.append(materials[m.material])

    # Round-trip
    obj["jmx_source"] = filepath
    obj["jmx_material"] = m.material
    obj["jmx_vertex_flag"] = m.vertex_flag
    obj["jmx_nav_flag"] = m.nav_flag
    return obj


# ---------------------------------------------------------------------- BSK

def import_bsk(filepath: str, collection=None):
    """Importa un esqueleto .bsk como armature."""
    skel = bsk.read(_read(filepath))

    arm_data = bpy.data.armatures.new(os.path.basename(filepath))
    arm_obj = bpy.data.objects.new(arm_data.name, arm_data)
    (collection or bpy.context.collection).objects.link(arm_obj)

    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        # El bind pose para el skinning es la CADENA de transformaciones
        # relativas al padre (rot/trans_to_parent), NO el campo to_world.
        # En la mayoría de huesos coinciden, pero en algunos (p.ej.
        # Spine_Base) to_world diverge, y como la animación .ban también va
        # en espacio relativo-al-padre, construir el bind desde to_world
        # rompe la deformación (la malla se retuerce al animar). Se acumula
        # el mundo desde la raíz. Los .bsk listan padres antes que hijos.
        world_mats = {}
        edit_bones = {}
        for b in skel.bones:
            rel = coords.matrix_to_blender(b.rot_to_parent, b.trans_to_parent)
            parent_w = world_mats.get(b.parent)
            world_mats[b.name] = (parent_w @ rel) if parent_w is not None else rel

            eb = arm_data.edit_bones.new(b.name)
            eb.tail = (0.0, 0.05, 0.0)   # longitud provisional; define el eje
            eb.matrix = world_mats[b.name]
            edit_bones[b.name] = eb

        for b in skel.bones:
            if b.parent and b.parent in edit_bones:
                edit_bones[b.name].parent = edit_bones[b.parent]

        # Alargar cada hueso hacia sus hijos SOLO en longitud (eb.length no
        # cambia la orientación/bind, solo mueve el tail sobre el eje del
        # hueso), para que el armature sea visible sin romper el skinning.
        for b in skel.bones:
            eb = edit_bones[b.name]
            childs = [edit_bones[c] for c in b.children if c in edit_bones]
            if childs:
                center = sum((c.head for c in childs), Vector()) / len(childs)
                d = (center - eb.head).length
                if d > 1e-4:
                    eb.length = d
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")

    # Rest pose relativa al padre, necesaria para mapear animaciones .ban
    arm_obj["jmx_source"] = filepath
    for b in skel.bones:
        arm_obj["jmx_bone_type_" + b.name] = b.type
        # La relativa al padre DEL ARCHIVO se guarda en el hueso porque en
        # algunos .bsk (p. ej. flame_captain: Spine_Base) NO coincide con
        # la derivada de las posiciones mundiales. El motor usa esta para
        # huesos sin pista en el .ban, así que import_ban la necesita.
        bone = arm_data.bones.get(b.name)
        if bone is not None:
            bone["jmx_rest_rel"] = (list(b.rot_to_parent)
                                    + list(b.trans_to_parent))
    return arm_obj, skel


# ---------------------------------------------------------------------- BAN

def import_ban(filepath: str, arm_obj, skel=None):
    """Importa una animación .ban como Action sobre el armature dado.

    La pista .ban da la transformación de cada hueso RELATIVA AL PADRE.
    Blender compone la pose como:
        pose = pose_padre @ (rest_padre⁻¹ @ rest_hueso) @ basis
    así que para que pose == pose_padre @ anim_relativa:
        basis = rest_relativa⁻¹ @ anim_relativa

    rest_relativa se toma de bone.matrix_local, que import_bsk construye
    acumulando rot_to_parent (el mismo espacio en que va el .ban). Así el
    bind coincide con el skinning del motor y la malla deforma bien.
    """
    a = ban.read(_read(filepath))

    action = bpy.data.actions.new(a.name or os.path.basename(filepath))
    # fake_user: sin esto Blender descarta al guardar toda acción que no
    # esté asignada como activa (solo puede haber UNA activa por armature)
    action.use_fake_user = True
    arm_obj.animation_data_create()
    arm_obj.animation_data.action = action

    fps = a.fps or 30
    rest_rel = {}
    for bone in arm_obj.data.bones:
        if bone.parent:
            rest_rel[bone.name] = (bone.parent.matrix_local.inverted()
                                   @ bone.matrix_local)
        else:
            rest_rel[bone.name] = bone.matrix_local.copy()

    skipped = []
    for track in a.tracks:
        pbone = arm_obj.pose.bones.get(track.name)
        rest = rest_rel.get(track.name)
        if pbone is None or rest is None:
            # El .ban anima un hueso que no está en este .bsk: nombres que
            # no calzan (mob mal emparejado, o versión distinta del rig)
            skipped.append(track.name)
            continue
        rest_inv = rest.inverted()
        pbone.rotation_mode = "QUATERNION"

        prev_quat = None
        for ki, (rot, trans) in enumerate(track.keyframes):
            t_ms = a.key_times[ki] if ki < len(a.key_times) else ki * 1000 // fps
            frame = t_ms * fps / 1000.0

            anim = coords.matrix_to_blender(rot, trans)
            basis = rest_inv @ anim
            loc, quat, _ = basis.decompose()

            # q y -q son la misma rotación, pero Blender interpola cada
            # componente por separado (no slerp): si dos keyframes seguidos
            # quedan en hemisferios opuestos, el hueso gira 360° de más
            # entre ellos -> geometría "en abanico" al reproducir. Se
            # fuerza continuidad de signo contra el keyframe anterior.
            if prev_quat is not None and prev_quat.dot(quat) < 0.0:
                quat = -quat
            prev_quat = quat.copy()

            pbone.location = loc
            pbone.rotation_quaternion = quat
            pbone.keyframe_insert("location", frame=frame, group=track.name)
            pbone.keyframe_insert("rotation_quaternion", frame=frame,
                                  group=track.name)

    # Bezier (interpolación por defecto de Blender) puede sobre-oscilar
    # entre keyframes de cuaterniones dispersos, exagerando aún más el
    # problema anterior. Lineal es más predecible para datos "bakeados".
    for fcu in iter_fcurves(action):
        for kp in fcu.keyframe_points:
            kp.interpolation = "LINEAR"

    # Huesos SIN pista en el .ban: el motor los deja en la transformación
    # relativa al padre del .bsk, que puede NO coincidir con el rest pose
    # del armature (construido desde las posiciones mundiales). Se les
    # inserta un keyframe que los clava en la relativa del archivo.
    # Caso real: Spine_Base del flame_captain difiere en ~12 unidades, y
    # de él cuelgan brazos, cabeza y alas.
    tracked = {t.name for t in a.tracks}
    for bone in arm_obj.data.bones:
        if bone.name in tracked:
            continue
        rest = rest_rel.get(bone.name)
        pbone = arm_obj.pose.bones.get(bone.name)
        if rest is None or pbone is None:
            continue
        raw = bone.get("jmx_rest_rel")
        if raw is not None and len(raw) == 7:
            file_rel = coords.matrix_to_blender(tuple(raw[:4]), tuple(raw[4:]))
        elif skel is not None and skel.find(bone.name):
            sb = skel.find(bone.name)
            file_rel = coords.matrix_to_blender(sb.rot_to_parent,
                                                sb.trans_to_parent)
        else:
            file_rel = rest
        basis = rest.inverted() @ file_rel
        loc, quat, _ = basis.decompose()
        pbone.rotation_mode = "QUATERNION"
        pbone.location = loc
        pbone.rotation_quaternion = quat
        pbone.keyframe_insert("location", frame=0, group=bone.name)
        pbone.keyframe_insert("rotation_quaternion", frame=0, group=bone.name)

    if skipped:
        print(f"[JMX] import_ban {os.path.basename(filepath)}: "
              f"{len(skipped)} huesos animados no existen en '{arm_obj.name}': "
              f"{', '.join(skipped)}")

    action["jmx_source"] = filepath
    action["jmx_type"] = a.type
    action["jmx_fps"] = fps
    action["jmx_duration_ms"] = a.duration_ms
    action["jmx_skipped_bones"] = ", ".join(skipped)

    # Además de dejarla activa, se guarda cada acción como pista NLA muteada
    # ("stash"): así TODAS las animaciones importadas quedan visibles en el
    # editor NLA y se cambia entre ellas desde el Action Editor.
    track = arm_obj.animation_data.nla_tracks.new()
    track.name = action.name
    track.mute = True
    track.strips.new(action.name, 0, action)
    return action


# ---------------------------------------------------------------------- BSR

def _guess_data_root(filepath: str, internal_paths) -> str:
    """Deduce la carpeta Data subiendo desde el .bsr hasta que alguna de sus
    rutas internas (p. ej. "prim\\mesh\\...") exista en disco."""
    samples = [p for p in internal_paths if p][:4]
    if not samples:
        return ""
    d = os.path.dirname(os.path.abspath(filepath))
    while True:
        for p in samples:
            if os.path.exists(_resolve(d, p)):
                return d
        parent = os.path.dirname(d)
        if parent == d:
            return ""
        d = parent


def import_efp(filepath: str, collection=None):
    """Importa un efecto de partículas .efp como jerarquía de empties.

    Cada EFStoredObject se vuelve un Empty con custom props editables
    (emisión, fuerza/gravedad, texturas). El árbol se preserva por índice
    de preorden ("jmx_efp_idx") para reescribir exactamente al exportar,
    releyendo el archivo original como plantilla.
    """
    e = eff.read(_read(filepath))
    col = collection or bpy.context.collection

    empties = []

    def make_empty(o, parent, depth, idx):
        em = bpy.data.objects.new(f"EFP:{o.name or 'obj'}", None)
        em.empty_display_type = "PLAIN_AXES"
        em.empty_display_size = 0.1
        col.objects.link(em)
        if parent:
            em.parent = parent
        em.location = (0.0, 0.0, -0.25 * depth)  # solo para legibilidad
        em["jmx_efp_idx"] = idx
        em["jmx_efp_name"] = o.name

        # Emisión (StaticEmit del emitterSourceList)
        se = eff.find_source(o.emitter_sources, "StaticEmit")
        if se:
            vals = eff.staticemit_get(se.param)
            if vals:
                mn, mx, burst, unk, spawn = vals
                em["jmx_emit_min"] = mn
                em["jmx_emit_max"] = mx
                em["jmx_emit_burst"] = burst
                em["jmx_emit_spawn"] = spawn

        # Fuerza / gravedad (primer Force del controlador Program)
        for c in o.controllers:
            if c.name == "Program" and c.program:
                f = eff.find_source(c.program, "Force")
                if f:
                    v = eff.vector_get(f.param)
                    if v:
                        em["jmx_force"] = list(v)
                cv = eff.find_source(c.program, "SetConeVel")
                if cv and cv.param.raw:
                    em["jmx_conevel"] = list(
                        __import__("struct").unpack_from("<3f", cv.param.raw, 0))
                break

        # Texturas y mallas (resource)
        texs, meshes = [], []
        for mesh, tlist in o.resource.meshes:
            if mesh:
                meshes.append(mesh)
            texs.extend(tlist)
        if texs:
            em["jmx_textures"] = ";".join(texs)
        if meshes:
            em["jmx_meshes"] = ";".join(meshes)

        empties.append(em)
        return em

    idx_counter = [0]

    def recurse(o, parent, depth):
        idx = idx_counter[0]
        idx_counter[0] += 1
        em = make_empty(o, parent, depth, idx)
        for child in o.children:
            recurse(child, em, depth + 1)
        return em

    root_empty = recurse(e.root, None, 0)
    root_empty["jmx_efp_source"] = filepath
    root_empty["jmx_efp_version"] = e.version
    root_empty["jmx_efp_rootscale"] = e.root_scale
    return root_empty


def import_bsr(filepath: str, data_root: str, import_anims: bool = True):
    """Importa un recurso .bsr completo: materiales, mallas, esqueleto y
    animaciones, resolviendo las rutas contra la carpeta Data extraída."""
    from ..formats import bsr as bsr_fmt
    res = bsr_fmt.read(_read(filepath))

    if not data_root:
        candidates = ([p for _i, p in res.material_sets]
                      + [p for p, _u in res.mesh_paths]
                      + ([res.skeleton_path] if res.skeleton_path else []))
        data_root = _guess_data_root(filepath, candidates)
        if data_root:
            print(f"[JMX] Data root deducida: {data_root}")
            # Se guarda en la escena para los siguientes imports (la
            # propiedad solo existe con el addon registrado)
            if hasattr(bpy.context.scene, "jmx_data_root"):
                bpy.context.scene.jmx_data_root = data_root

    col = bpy.data.collections.new(res.name or os.path.basename(filepath))
    bpy.context.scene.collection.children.link(col)

    # 1) Materiales (todos los sets)
    materials = {}
    for _mat_id, path in res.material_sets:
        full = _resolve(data_root, path)
        if os.path.exists(full):
            materials.update(import_bmt(full, data_root))

    # 2) Esqueleto
    arm_obj = skel = None
    if res.skeleton_path:
        full = _resolve(data_root, res.skeleton_path)
        if os.path.exists(full):
            arm_obj, skel = import_bsk(full, collection=col)

    # 3) Mallas
    for path, _unk in res.mesh_paths:
        full = _resolve(data_root, path)
        if not os.path.exists(full):
            print(f"[JMX] Malla no encontrada: {full}")
            continue
        obj = import_bms(full, materials=materials, collection=col)
        if arm_obj:
            obj.parent = arm_obj
            mod = obj.modifiers.new("Armature", "ARMATURE")
            mod.object = arm_obj

    # 4) Animaciones
    if import_anims and arm_obj and skel:
        for path in res.anim_paths:
            full = _resolve(data_root, path)
            if os.path.exists(full):
                import_ban(full, arm_obj, skel)

    col["jmx_source"] = filepath
    return col
