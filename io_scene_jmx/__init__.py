bl_info = {
    "name": "Silkroad Online JMX Formats (vSRO)",
    "author": "addons-vsro",
    "version": (0, 1, 0),
    "blender": (3, 6, 0),
    "location": "File > Import/Export, Sidebar > SRO",
    "description": "Importa/edita/exporta formatos JMX de Silkroad Online: "
                   ".bsr .bms .bmt .bsk .ban .ddj",
    "category": "Import-Export",
}


def register():
    from .blender import ops
    ops.register()


def unregister():
    from .blender import ops
    ops.unregister()
