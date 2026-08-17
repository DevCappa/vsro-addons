"""Exportadores: reconstruyen archivos JMX desde datos de Blender.

Estrategia de plantilla: si el objeto tiene "jmx_source" se relee el archivo
original y solo se sustituye lo editable (vértices, caras, UVs, pesos),
conservando flags, unknowns y secciones crudas (cloth, bbox, navmesh).
Sin plantilla se genera un BMS mínimo válido.
"""

import os

import bpy
from mathutils import Matrix, Quaternion, Vector

import struct

from ..formats import bms, ddj, bsk, ban, eff
from . import coords


def _mesh_eval(obj, apply_modifiers: bool):
    if apply_modifiers:
        depsgraph = bpy.context.evaluated_depsgraph_get()
        return obj.evaluated_get(depsgraph).to_mesh()
    return obj.data


def export_bms(obj, filepath: str, apply_modifiers: bool = False) -> str:
    """Exporta un objeto malla a .bms.

    Los vértices BMS llevan la UV integrada, así que se separan los vértices
    de Blender por (índice, uv): cada combinación única se convierte en un
    vértice BMS. Esto replica lo que hace cualquier exportador DirectX.
    """
    template_path = obj.get("jmx_source", "")
    if template_path and os.path.exists(template_path):
        with open(template_path, "rb") as f:
            m = bms.read(f.read())
    else:
        m = bms.BMS()
        m.name = obj.name
        m.material = obj.get("jmx_material", "")

    mesh = _mesh_eval(obj, apply_modifiers)
    mesh.calc_loop_triangles()
    uv_layer = mesh.uv_layers.active

    # Pesos por vértice de Blender: top-2 grupos cuyo nombre sea un hueso
    bone_names = [g.name for g in obj.vertex_groups]
    weights_per_vertex = []
    if bone_names:
        for v in mesh.vertices:
            pairs = sorted(((g.weight, g.group) for g in v.groups),
                           reverse=True)[:2]
            total = sum(w for w, _ in pairs) or 1.0
            norm = [(g, w / total) for w, g in pairs]
            while len(norm) < 2:
                norm.append((0, 0.0))
            (b1, w1), (b2, w2) = norm
            weights_per_vertex.append(
                (b1, round(w1 * 0xFFFF), b2, round(w2 * 0xFFFF)))

    # Separar vértices por (vert, uv)
    key_to_index = {}
    new_vertices = []
    new_skin = []
    new_faces = []

    for tri in mesh.loop_triangles:
        idx = []
        for loop_i in tri.loops:
            loop = mesh.loops[loop_i]
            vi = loop.vertex_index
            uv = tuple(uv_layer.data[loop_i].uv) if uv_layer else (0.0, 0.0)
            key = (vi, uv)
            if key not in key_to_index:
                v = bms.Vertex()
                v.position = coords.pos_to_sro(mesh.vertices[vi].co)
                v.normal = coords.pos_to_sro(loop.normal)
                v.uv = (uv[0], 1.0 - uv[1])  # V invertida de vuelta a DX
                key_to_index[key] = len(new_vertices)
                new_vertices.append(v)
                if weights_per_vertex:
                    new_skin.append(weights_per_vertex[vi])
            idx.append(key_to_index[key])
        # Deshacer el flip de winding del import
        new_faces.append(coords.flip_face(tuple(idx)))

    if len(new_vertices) > 0xFFFF:
        raise ValueError(
            f"{obj.name}: {len(new_vertices)} vértices tras separar por UV; "
            "el formato BMS usa índices de 16 bits (máx. 65535)")

    m.vertices = new_vertices
    m.faces = new_faces
    if bone_names:
        m.bone_names = bone_names
        m.skin = new_skin
    m.name = obj.get("jmx_name", m.name) or obj.name
    m.material = obj.get("jmx_material", m.material)

    # La plantilla puede traer flags que requieren datos por vértice que
    # Blender no regeneró (lightmap UV, morphing): se limpian si no existen.
    if m.vertex_flag & bms.VF_LIGHTMAP_UV and not any(
            v.uv_lightmap for v in m.vertices):
        m.vertex_flag &= ~bms.VF_LIGHTMAP_UV
        m.lightmap_path = ""
    if m.vertex_flag & bms.VF_MORPHING:
        m.vertex_flag &= ~bms.VF_MORPHING
    if m.vertex_flag & bms.VF_EXTRA_VECTORS:
        m.vertex_flag &= ~bms.VF_EXTRA_VECTORS
        m.extra_vectors = []

    data = bms.write(m)
    with open(filepath, "wb") as f:
        f.write(data)
    return filepath


def export_ddj(image, filepath: str):
    """Guarda una imagen de Blender como .ddj (debe poder salvarse a DDS)."""
    src = image.get("jmx_source", "")
    dds_path = os.path.splitext(filepath)[0] + ".dds"

    if image.filepath and image.filepath.lower().endswith(".dds"):
        dds_path = bpy.path.abspath(image.filepath)
    elif not os.path.exists(dds_path):
        raise ValueError(
            "Blender no escribe DDS de forma nativa: guarda la textura como "
            f"DDS externo primero ({dds_path}) usando texconv u otra herramienta")

    ddj.from_dds(dds_path, filepath,
                 texture_type=image.get("jmx_texture_type", ddj.TYPE_TEXTURE))
    return filepath


# ---------------------------------------------------------------------- BSK

def _bone_rest_matrices(arm_data):
    """{nombre: (matriz_mundo, matriz_relativa_al_padre)} desde el rest pose
    ACTUAL del armature (arm_data.bones), no desde ningún archivo plantilla,
    para reflejar ajustes manuales del bind pose hechos en Blender."""
    result = {}
    for bone in arm_data.bones:
        world_mat = bone.matrix_local
        rel_mat = (bone.parent.matrix_local.inverted() @ world_mat
                   if bone.parent else world_mat)
        result[bone.name] = (world_mat, rel_mat)
    return result


def export_bsk(arm_obj, filepath: str) -> str:
    """Exporta un armature a .bsk.

    Con "jmx_source" se usa el archivo original como plantilla para
    conservar 'type' y la transformación 'to_local' de cada hueso (su
    significado exacto no está documentado, así que no se recalcula); todo
    lo demás (jerarquía, rot/trans_to_parent, rot/trans_to_world) se deriva
    del rest pose actual del armature en Blender.
    """
    template_path = arm_obj.get("jmx_source", "")
    template = {}
    unk0 = unk1 = 0
    if template_path and os.path.exists(template_path):
        with open(template_path, "rb") as f:
            old = bsk.read(f.read())
        template = {b.name: b for b in old.bones}
        unk0, unk1 = old.unk0, old.unk1

    skel = bsk.BSK(unk0=unk0, unk1=unk1)
    rests = _bone_rest_matrices(arm_obj.data)

    for bone in arm_obj.data.bones:
        world_mat, rel_mat = rests[bone.name]
        tmpl = template.get(bone.name)

        b = bsk.Bone()
        b.name = bone.name
        b.parent = bone.parent.name if bone.parent else ""
        b.type = arm_obj.get("jmx_bone_type_" + bone.name,
                             tmpl.type if tmpl else bsk.BONE_TYPE_BONE)
        b.rot_to_parent = coords.quat_to_sro(rel_mat.to_quaternion())
        b.trans_to_parent = coords.pos_to_sro(rel_mat.translation)
        b.rot_to_world = coords.quat_to_sro(world_mat.to_quaternion())
        b.trans_to_world = coords.pos_to_sro(world_mat.translation)
        if tmpl:
            b.rot_to_local = tmpl.rot_to_local
            b.trans_to_local = tmpl.trans_to_local
        else:
            b.rot_to_local = b.rot_to_world
            b.trans_to_local = b.trans_to_world
        b.children = [c.name for c in bone.children]
        skel.bones.append(b)

    data = bsk.write(skel)
    with open(filepath, "wb") as f:
        f.write(data)
    return filepath


# ---------------------------------------------------------------------- BAN

def export_ban(arm_obj, action, filepath: str) -> str:
    """Exporta una Action del armature a .ban.

    Recorre los fcurves de 'pose.bones["<hueso>"].location/rotation_quaternion'
    de la action indicada, muestrea cada frame con keyframes y deshace la
    conversión de import_ban: anim_relativa = rest_relativa @ basis.
    La rest relativa se toma del armature ACTUAL (no de un .bsk plantilla),
    para que coincida si el bind pose fue ajustado a mano en Blender.
    """
    fps = action.get("jmx_fps") or bpy.context.scene.render.fps
    a_type = action.get("jmx_type", ban.TYPE_ONESHOT)

    from .import_ops import iter_fcurves

    bone_curves = {}  # nombre_hueso -> {"location": {idx: fcu}, "rotation_quaternion": {idx: fcu}}
    frames = set()
    for fcu in iter_fcurves(action):
        dp = fcu.data_path
        if not dp.startswith('pose.bones["'):
            continue
        bone_name = dp.split('"')[1]
        prop = dp.rsplit(".", 1)[-1]
        if prop not in ("location", "rotation_quaternion"):
            continue
        bone_curves.setdefault(bone_name, {}).setdefault(prop, {})[fcu.array_index] = fcu
        frames.update(kp.co.x for kp in fcu.keyframe_points)

    frames = sorted(frames) or [0.0]
    key_times = [round(f * 1000.0 / fps) for f in frames]

    rests = {name: rel for name, (_world, rel) in
             _bone_rest_matrices(arm_obj.data).items()}

    a = ban.BAN(name=action.name,
                duration_ms=key_times[-1] if key_times else 0,
                fps=fps, type=a_type, key_times=key_times)

    skipped = []
    for bone_name, curves in bone_curves.items():
        rest = rests.get(bone_name)
        if rest is None:
            # La action anima un hueso que ya no existe en este armature
            skipped.append(bone_name)
            continue

        loc_fcus = curves.get("location", {})
        rot_fcus = curves.get("rotation_quaternion", {})
        track = ban.BoneTrack(name=bone_name)

        for f in frames:
            loc = Vector(loc_fcus[i].evaluate(f) if i in loc_fcus else 0.0
                         for i in range(3))
            wxyz = [rot_fcus[i].evaluate(f) if i in rot_fcus else
                    (1.0 if i == 0 else 0.0) for i in range(4)]
            quat = Quaternion(wxyz).normalized()

            basis = Matrix.Translation(loc) @ quat.to_matrix().to_4x4()
            anim = rest @ basis
            track.keyframes.append((
                coords.quat_to_sro(anim.to_quaternion()),
                coords.pos_to_sro(anim.translation),
            ))
        a.tracks.append(track)

    if skipped:
        print(f"[JMX] export_ban {os.path.basename(filepath)}: "
              f"{len(skipped)} huesos animados no existen en el armature "
              f"'{arm_obj.name}': {', '.join(skipped)}")

    data = ban.write(a)
    with open(filepath, "wb") as f:
        f.write(data)
    return filepath


# ---------------------------------------------------------------------- EFP

def _collect_efp_empties(root_empty):
    """{jmx_efp_idx: empty} de root_empty y todos sus descendientes."""
    result = {}

    def rec(obj):
        if "jmx_efp_idx" in obj:
            result[int(obj["jmx_efp_idx"])] = obj
        for ch in obj.children:
            rec(ch)

    rec(root_empty)
    return result


def _apply_empty(obj_struct, empty):
    """Aplica los custom props editados de un Empty al EffObject (plantilla)."""
    # Emisión
    se = eff.find_source(obj_struct.emitter_sources, "StaticEmit")
    if se and "jmx_emit_spawn" in empty:
        vals = eff.staticemit_get(se.param)
        if vals:
            mn = int(empty.get("jmx_emit_min", vals[0]))
            mx = int(empty.get("jmx_emit_max", vals[1]))
            burst = int(empty.get("jmx_emit_burst", vals[2]))
            spawn = float(empty.get("jmx_emit_spawn", vals[4]))
            eff.staticemit_set(se.param, mn, mx, burst, vals[3], spawn)

    # Fuerza / velocidad de cono (controlador Program)
    for c in obj_struct.controllers:
        if c.name == "Program" and c.program:
            if "jmx_force" in empty:
                f = eff.find_source(c.program, "Force")
                if f:
                    fx, fy, fz = empty["jmx_force"]
                    eff.vector_set(f.param, fx, fy, fz)
            if "jmx_conevel" in empty:
                cv = eff.find_source(c.program, "SetConeVel")
                if cv and len(cv.param.raw) >= 12:
                    cx, cy, cz = empty["jmx_conevel"]
                    cv.param.raw = struct.pack("<3f", cx, cy, cz) + cv.param.raw[12:]
            break

    # Texturas y mallas (resource)
    if "jmx_textures" in empty:
        new_texs = [t for t in str(empty["jmx_textures"]).split(";") if t]
        ti = 0
        for mi, (mesh, tlist) in enumerate(obj_struct.resource.meshes):
            updated = []
            for _ in tlist:
                updated.append(new_texs[ti] if ti < len(new_texs) else _)
                ti += 1
            obj_struct.resource.meshes[mi] = (mesh, updated)
    if "jmx_meshes" in empty:
        new_meshes = [m for m in str(empty["jmx_meshes"]).split(";") if m]
        for mi, (mesh, tlist) in enumerate(obj_struct.resource.meshes):
            if mi < len(new_meshes):
                obj_struct.resource.meshes[mi] = (new_meshes[mi], tlist)


def export_efp(root_empty, filepath: str) -> str:
    """Reescribe un .efp aplicando los valores editados en la jerarquía de
    empties, releyendo el archivo origen como plantilla (round-trip fiel)."""
    source = root_empty.get("jmx_efp_source", "")
    if not source or not os.path.exists(source):
        raise ValueError(
            "El empty raíz no tiene 'jmx_efp_source' válido; reimporta el .efp")

    with open(source, "rb") as f:
        e = eff.read(f.read())

    empties = _collect_efp_empties(root_empty)
    for idx, (obj_struct, _depth) in enumerate(eff.iter_objects(e.root)):
        em = empties.get(idx)
        if em is not None:
            _apply_empty(obj_struct, em)

    # rootScale editable en el empty raíz
    if "jmx_efp_rootscale" in root_empty:
        e.root_scale = float(root_empty["jmx_efp_rootscale"])

    data = eff.write(e)
    with open(filepath, "wb") as f:
        f.write(data)
    return filepath


# ---------------------------------------------------------------------- BMT

from ..formats import bmt as _bmt


def _material_diffuse(mat):
    """Color base (RGBA) del material de Blender."""
    if mat.use_nodes:
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if bsdf:
            return tuple(bsdf.inputs["Base Color"].default_value)
    return tuple(mat.diffuse_color)


def _apply_material(m, mat):
    """Vuelca a un bmt.Material los valores editables del material Blender,
    tomando lo no editable de custom props (round-trip)."""
    m.diffuse = _material_diffuse(mat)
    if "jmx_flag" in mat:
        m.flag = int(mat["jmx_flag"])
    if "jmx_ambient" in mat:
        m.ambient = tuple(mat["jmx_ambient"])
    if "jmx_specular" in mat:
        m.specular = tuple(mat["jmx_specular"])
    if "jmx_emissive" in mat:
        m.emissive = tuple(mat["jmx_emissive"])
    if "jmx_diffuse_map" in mat:
        m.diffuse_map = str(mat["jmx_diffuse_map"])
    if "jmx_normal_map" in mat:
        m.normal_map = str(mat["jmx_normal_map"])


def export_bmt(materials, filepath: str) -> str:
    """Exporta una lista de materiales de Blender a un .bmt.

    Si los materiales vienen de un .bmt (custom prop 'jmx_source') se relee
    ese archivo como plantilla y se actualizan en su sitio (preserva orden,
    flags y unknowns); si no, se construye un .bmt nuevo desde cero.
    """
    template_path = ""
    for mat in materials:
        if mat.get("jmx_source", "").lower().endswith(".bmt"):
            template_path = mat["jmx_source"]
            break

    by_name = {mat.name: mat for mat in materials}

    if template_path and os.path.exists(template_path):
        with open(template_path, "rb") as f:
            b = _bmt.read(f.read())
        for tm in b.materials:
            bl = by_name.get(tm.name)
            if bl is not None:
                _apply_material(tm, bl)
    else:
        b = _bmt.BMT()
        for mat in materials:
            m = _bmt.Material(name=mat.name)
            _apply_material(m, mat)
            b.materials.append(m)

    data = _bmt.write(b)
    with open(filepath, "wb") as f:
        f.write(data)
    return filepath
