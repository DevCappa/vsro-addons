"""Operadores de Blender (File > Import/Export y panel lateral)."""

import os

import bpy
from bpy.props import BoolProperty, StringProperty
from bpy_extras.io_utils import ExportHelper, ImportHelper

from . import export_ops, import_ops


def _data_root(context) -> str:
    return context.scene.jmx_data_root


class JMX_OT_import_bsr(bpy.types.Operator, ImportHelper):
    """Importa un recurso .bsr con sus mallas, esqueleto y animaciones"""
    bl_idname = "jmx.import_bsr"
    bl_label = "Silkroad Resource (.bsr)"
    bl_options = {"REGISTER", "UNDO"}

    filename_ext = ".bsr"
    filter_glob: StringProperty(default="*.bsr", options={"HIDDEN"})
    import_anims: BoolProperty(name="Importar animaciones", default=True)

    def execute(self, context):
        root = _data_root(context)
        try:
            import_ops.import_bsr(self.filepath, root, self.import_anims)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        if not root:
            # import_bsr intenta deducir la raíz subiendo carpetas y, si lo
            # logra, la guarda en scene.jmx_data_root
            if context.scene.jmx_data_root:
                self.report({"INFO"},
                            f"Data root detectada: {context.scene.jmx_data_root}")
            else:
                self.report({"WARNING"},
                            "No se pudo deducir la carpeta Data: configura "
                            "'Data root' en el panel SRO (N) y reimporta")
        return {"FINISHED"}


class JMX_OT_import_bms(bpy.types.Operator, ImportHelper):
    """Importa una o varias mallas .bms"""
    bl_idname = "jmx.import_bms"
    bl_label = "Silkroad Mesh (.bms)"
    bl_options = {"REGISTER", "UNDO"}

    filename_ext = ".bms"
    filter_glob: StringProperty(default="*.bms", options={"HIDDEN"})
    files: bpy.props.CollectionProperty(type=bpy.types.OperatorFileListElement)
    directory: StringProperty(subtype="DIR_PATH")

    def execute(self, context):
        # Si hay un armature activo (importado de un .bsk), las mallas se
        # emparentan y reciben el modificador Armature automáticamente
        arm = context.active_object
        if not (arm and arm.type == "ARMATURE"):
            arm = None

        paths = [os.path.join(self.directory, f.name) for f in self.files] \
            if self.files else [self.filepath]
        for path in paths:
            try:
                obj = import_ops.import_bms(path)
                if arm and obj.vertex_groups:
                    obj.parent = arm
                    obj.modifiers.new("Armature", "ARMATURE").object = arm
            except Exception as e:
                self.report({"ERROR"}, f"{os.path.basename(path)}: {e}")
                return {"CANCELLED"}
        return {"FINISHED"}


class JMX_OT_import_bsk(bpy.types.Operator, ImportHelper):
    """Importa un esqueleto .bsk como armature"""
    bl_idname = "jmx.import_bsk"
    bl_label = "Silkroad Skeleton (.bsk)"
    bl_options = {"REGISTER", "UNDO"}

    filename_ext = ".bsk"
    filter_glob: StringProperty(default="*.bsk", options={"HIDDEN"})

    def execute(self, context):
        try:
            import_ops.import_bsk(self.filepath)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        return {"FINISHED"}


class JMX_OT_import_ban(bpy.types.Operator, ImportHelper):
    """Importa una o varias animaciones .ban sobre el armature activo
    (importado de .bsk). Cada una queda como Action + pista NLA"""
    bl_idname = "jmx.import_ban"
    bl_label = "Silkroad Animation (.ban)"
    bl_options = {"REGISTER", "UNDO"}

    filename_ext = ".ban"
    filter_glob: StringProperty(default="*.ban", options={"HIDDEN"})
    files: bpy.props.CollectionProperty(type=bpy.types.OperatorFileListElement)
    directory: StringProperty(subtype="DIR_PATH")

    def execute(self, context):
        arm = context.active_object
        if not arm or arm.type != "ARMATURE":
            self.report({"ERROR"},
                        "Selecciona un armature (importado de un .bsk) "
                        "como objeto activo")
            return {"CANCELLED"}

        # Releer el .bsk de origen para el pinning de huesos sin pista (p.ej.
        # Spine_Base): así funciona aunque el armature se importara con una
        # versión antigua del addon que no guardó 'jmx_rest_rel' por hueso.
        skel = None
        src = arm.get("jmx_source", "")
        if src and os.path.exists(src):
            from ..formats import bsk as bsk_fmt
            try:
                with open(src, "rb") as f:
                    skel = bsk_fmt.read(f.read())
            except Exception:
                skel = None

        paths = [os.path.join(self.directory, f.name) for f in self.files] \
            if self.files else [self.filepath]
        count = 0
        warnings = []
        for path in paths:
            try:
                action = import_ops.import_ban(path, arm, skel)
                count += 1
                if action.get("jmx_skipped_bones"):
                    warnings.append(
                        f"{os.path.basename(path)}: huesos sin coincidencia "
                        f"en el armature -> {action['jmx_skipped_bones']}")
            except Exception as e:
                self.report({"ERROR"}, f"{os.path.basename(path)}: {e}")
                return {"CANCELLED"}
        self.report({"INFO"},
                    f"{count} animaciones importadas; cámbialas en el "
                    "Action Editor o desmuteando su pista NLA")
        for w in warnings:
            self.report({"WARNING"}, w)
        return {"FINISHED"}


class JMX_OT_import_ddj(bpy.types.Operator, ImportHelper):
    """Importa una textura .ddj"""
    bl_idname = "jmx.import_ddj"
    bl_label = "Silkroad Texture (.ddj)"
    bl_options = {"REGISTER", "UNDO"}

    filename_ext = ".ddj"
    filter_glob: StringProperty(default="*.ddj", options={"HIDDEN"})

    def execute(self, context):
        try:
            import_ops.import_ddj(self.filepath)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        return {"FINISHED"}


class JMX_OT_import_bmt(bpy.types.Operator, ImportHelper):
    """Importa un set de materiales .bmt (crea los materiales en el .blend;
    luego asígnalos a las mallas que correspondan)"""
    bl_idname = "jmx.import_bmt"
    bl_label = "Silkroad Material (.bmt)"
    bl_options = {"REGISTER", "UNDO"}

    filename_ext = ".bmt"
    filter_glob: StringProperty(default="*.bmt", options={"HIDDEN"})

    def execute(self, context):
        root = _data_root(context)
        try:
            mats = import_ops.import_bmt(self.filepath, root)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        self.report({"INFO"},
                    f"{len(mats)} materiales creados: {', '.join(mats)[:120]}")
        return {"FINISHED"}


class JMX_OT_export_bmt(bpy.types.Operator, ExportHelper):
    """Exporta a .bmt los materiales del objeto activo (o todos los
    materiales JMX si el objeto no tiene)"""
    bl_idname = "jmx.export_bmt"
    bl_label = "Silkroad Material (.bmt)"

    filename_ext = ".bmt"
    filter_glob: StringProperty(default="*.bmt", options={"HIDDEN"})

    def _gather(self, context):
        obj = context.active_object
        mats = []
        if obj and obj.type == "MESH":
            mats = [ms.material for ms in obj.material_slots if ms.material]
        if not mats:
            mats = [m for m in bpy.data.materials if "jmx_flag" in m]
        return mats

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        has_obj_mats = bool(obj and obj.type == "MESH" and obj.data.materials)
        return has_obj_mats or any("jmx_flag" in m for m in bpy.data.materials)

    def execute(self, context):
        mats = self._gather(context)
        if not mats:
            self.report({"ERROR"}, "No hay materiales para exportar")
            return {"CANCELLED"}
        try:
            export_ops.export_bmt(mats, self.filepath)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        self.report({"INFO"}, f"{len(mats)} materiales -> {self.filepath}")
        return {"FINISHED"}


class JMX_OT_import_efp(bpy.types.Operator, ImportHelper):
    """Importa un efecto de partículas .efp como jerarquía de empties
    editables (emisión, fuerza/gravedad, texturas)"""
    bl_idname = "jmx.import_efp"
    bl_label = "Silkroad Effect (.efp)"
    bl_options = {"REGISTER", "UNDO"}

    filename_ext = ".efp"
    filter_glob: StringProperty(default="*.efp;*.eff", options={"HIDDEN"})

    def execute(self, context):
        try:
            root = import_ops.import_efp(self.filepath)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        n = sum(1 for o in bpy.data.objects if "jmx_efp_idx" in o
                and o.get("jmx_efp_source") or "jmx_efp_idx" in o)
        context.view_layer.objects.active = root
        self.report({"INFO"},
                    "Efecto importado; edita las props en el panel SRO o en "
                    "Object Properties ▸ Custom Properties, luego exporta .efp")
        return {"FINISHED"}


class JMX_OT_export_efp(bpy.types.Operator, ExportHelper):
    """Exporta el efecto .efp reescribiendo los valores editados en la
    jerarquía de empties (selecciona el empty raíz del efecto)"""
    bl_idname = "jmx.export_efp"
    bl_label = "Silkroad Effect (.efp)"

    filename_ext = ".efp"
    filter_glob: StringProperty(default="*.efp;*.eff", options={"HIDDEN"})

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        # raíz o cualquier empty del efecto (se busca la raíz al ejecutar)
        return obj is not None and ("jmx_efp_source" in obj
                                    or "jmx_efp_idx" in obj)

    def execute(self, context):
        obj = context.active_object
        # subir hasta el empty raíz (el que tiene jmx_efp_source)
        root = obj
        while root is not None and "jmx_efp_source" not in root:
            root = root.parent
        if root is None:
            self.report({"ERROR"},
                        "No se encontró el empty raíz del efecto "
                        "(el que tiene 'jmx_efp_source')")
            return {"CANCELLED"}
        try:
            export_ops.export_efp(root, self.filepath)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        self.report({"INFO"}, f"Exportado {self.filepath}")
        return {"FINISHED"}


class JMX_OT_export_bms(bpy.types.Operator, ExportHelper):
    """Exporta el objeto malla activo a .bms"""
    bl_idname = "jmx.export_bms"
    bl_label = "Silkroad Mesh (.bms)"

    filename_ext = ".bms"
    filter_glob: StringProperty(default="*.bms", options={"HIDDEN"})
    apply_modifiers: BoolProperty(name="Aplicar modificadores", default=False)

    @classmethod
    def poll(cls, context):
        return context.active_object and context.active_object.type == "MESH"

    def execute(self, context):
        try:
            export_ops.export_bms(context.active_object, self.filepath,
                                  self.apply_modifiers)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        self.report({"INFO"}, f"Exportado {self.filepath}")
        return {"FINISHED"}


def _active_image(context):
    """Textura a exportar: la primera Image Texture del material activo del
    objeto activo (la misma que import_bmt conecta al importar)."""
    obj = context.active_object
    mat = obj.active_material if obj else None
    if not mat or not mat.use_nodes:
        return None
    for node in mat.node_tree.nodes:
        if node.type == "TEX_IMAGE" and node.image:
            return node.image
    return None


class JMX_OT_export_bsk(bpy.types.Operator, ExportHelper):
    """Exporta el armature activo a .bsk"""
    bl_idname = "jmx.export_bsk"
    bl_label = "Silkroad Skeleton (.bsk)"

    filename_ext = ".bsk"
    filter_glob: StringProperty(default="*.bsk", options={"HIDDEN"})

    @classmethod
    def poll(cls, context):
        return context.active_object and context.active_object.type == "ARMATURE"

    def execute(self, context):
        try:
            export_ops.export_bsk(context.active_object, self.filepath)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        self.report({"INFO"}, f"Exportado {self.filepath}")
        return {"FINISHED"}


class JMX_OT_export_ban(bpy.types.Operator, ExportHelper):
    """Exporta la Action activa del armature a .ban (cámbiala primero en el
    Action Editor o desmuteando su pista NLA si quieres exportar otra)"""
    bl_idname = "jmx.export_ban"
    bl_label = "Silkroad Animation (.ban)"

    filename_ext = ".ban"
    filter_glob: StringProperty(default="*.ban", options={"HIDDEN"})

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return bool(obj and obj.type == "ARMATURE" and obj.animation_data
                    and obj.animation_data.action)

    def execute(self, context):
        arm = context.active_object
        action = arm.animation_data.action
        try:
            export_ops.export_ban(arm, action, self.filepath)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        self.report({"INFO"},
                    f"Exportada acción '{action.name}' a {self.filepath}")
        return {"FINISHED"}


class JMX_OT_export_ddj(bpy.types.Operator, ExportHelper):
    """Exporta la textura del material activo del objeto activo a .ddj"""
    bl_idname = "jmx.export_ddj"
    bl_label = "Silkroad Texture (.ddj)"

    filename_ext = ".ddj"
    filter_glob: StringProperty(default="*.ddj", options={"HIDDEN"})

    @classmethod
    def poll(cls, context):
        return _active_image(context) is not None

    def execute(self, context):
        img = _active_image(context)
        try:
            export_ops.export_ddj(img, self.filepath)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        self.report({"INFO"}, f"Exportado {self.filepath}")
        return {"FINISHED"}


class JMX_PT_sidebar(bpy.types.Panel):
    bl_label = "Silkroad JMX"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "SRO"

    def draw(self, context):
        layout = self.layout
        layout.prop(context.scene, "jmx_data_root")
        col = layout.column(align=True)
        col.label(text="Importar:")
        col.operator("jmx.import_bsr", text="Recurso (.bsr)")
        col.operator("jmx.import_bms", text="Malla (.bms)")
        col.operator("jmx.import_bsk", text="Esqueleto (.bsk)")
        col.operator("jmx.import_ban", text="Animación (.ban)")
        col.operator("jmx.import_ddj", text="Textura (.ddj)")
        col.operator("jmx.import_bmt", text="Material (.bmt)")
        col.operator("jmx.import_efp", text="Efecto (.efp)")
        col = layout.column(align=True)
        col.label(text="Exportar:")
        col.operator("jmx.export_bms", text="Malla activa (.bms)")
        col.operator("jmx.export_bsk", text="Esqueleto activo (.bsk)")
        col.operator("jmx.export_ban", text="Acción activa (.ban)")
        col.operator("jmx.export_ddj", text="Textura activa (.ddj)")
        col.operator("jmx.export_bmt", text="Material (.bmt)")
        col.operator("jmx.export_efp", text="Efecto (.efp)")

        obj = context.active_object
        if obj and "jmx_source" in obj:
            layout.separator()
            layout.label(text="Origen JMX:")
            layout.label(text=os.path.basename(obj["jmx_source"]))


class JMX_PT_efp(bpy.types.Panel):
    """Edición de las propiedades del objeto de efecto (.efp) seleccionado."""
    bl_label = "Efecto de partículas (.efp)"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "SRO"

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and "jmx_efp_idx" in obj

    def draw(self, context):
        layout = self.layout
        obj = context.active_object
        layout.label(text=f"Objeto: {obj.get('jmx_efp_name', obj.name)}")

        if "jmx_efp_rootscale" in obj:
            layout.prop(obj, '["jmx_efp_rootscale"]', text="Escala raíz")

        if "jmx_emit_spawn" in obj:
            box = layout.box()
            box.label(text="Emisión (StaticEmit):")
            box.prop(obj, '["jmx_emit_min"]', text="Mín")
            box.prop(obj, '["jmx_emit_max"]', text="Máx")
            box.prop(obj, '["jmx_emit_burst"]', text="Burst")
            box.prop(obj, '["jmx_emit_spawn"]', text="SpawnRate")

        if "jmx_force" in obj:
            box = layout.box()
            box.label(text="Fuerza / gravedad:")
            box.prop(obj, '["jmx_force"]', text="")
        if "jmx_conevel" in obj:
            box = layout.box()
            box.label(text="Velocidad de cono:")
            box.prop(obj, '["jmx_conevel"]', text="")

        if "jmx_textures" in obj:
            box = layout.box()
            box.label(text="Texturas (; separadas):")
            box.prop(obj, '["jmx_textures"]', text="")
        if "jmx_meshes" in obj:
            box = layout.box()
            box.label(text="Mallas (; separadas):")
            box.prop(obj, '["jmx_meshes"]', text="")

        if "jmx_efp_source" in obj:
            layout.separator()
            layout.operator("jmx.export_efp", text="Exportar efecto (.efp)")


CLASSES = (
    JMX_OT_import_bsr,
    JMX_OT_import_bms,
    JMX_OT_import_bsk,
    JMX_OT_import_ban,
    JMX_OT_import_ddj,
    JMX_OT_import_bmt,
    JMX_OT_import_efp,
    JMX_OT_export_bms,
    JMX_OT_export_bsk,
    JMX_OT_export_ban,
    JMX_OT_export_ddj,
    JMX_OT_export_bmt,
    JMX_OT_export_efp,
    JMX_PT_sidebar,
    JMX_PT_efp,
)


def menu_import(self, context):
    self.layout.operator("jmx.import_bsr")
    self.layout.operator("jmx.import_bms")
    self.layout.operator("jmx.import_bsk")
    self.layout.operator("jmx.import_ban")
    self.layout.operator("jmx.import_ddj")
    self.layout.operator("jmx.import_bmt")
    self.layout.operator("jmx.import_efp")


def menu_export(self, context):
    self.layout.operator("jmx.export_bms")
    self.layout.operator("jmx.export_bsk")
    self.layout.operator("jmx.export_ban")
    self.layout.operator("jmx.export_ddj")
    self.layout.operator("jmx.export_bmt")
    self.layout.operator("jmx.export_efp")


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.jmx_data_root = StringProperty(
        name="Data root",
        description="Carpeta con el contenido extraído de Data.pk2 (y Media.pk2); "
                    "las rutas internas de los .bsr/.bmt se resuelven contra ella",
        subtype="DIR_PATH",
        default="",
    )
    bpy.types.TOPBAR_MT_file_import.append(menu_import)
    bpy.types.TOPBAR_MT_file_export.append(menu_export)


def unregister():
    bpy.types.TOPBAR_MT_file_import.remove(menu_import)
    bpy.types.TOPBAR_MT_file_export.remove(menu_export)
    del bpy.types.Scene.jmx_data_root
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
