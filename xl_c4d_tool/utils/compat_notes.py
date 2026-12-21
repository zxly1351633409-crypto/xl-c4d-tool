"""Read-only compatibility notes for isolated 2908 assets and their old projects."""
_PORTS = {"XL_运动挤压": ("步数",), "C4D_样条_齿轮": ("齿数", "数量")}
_ROOTS = (*_PORTS, "XL_克隆镜像", "XL_克隆转矩阵", "XL_分裂实例")


def _notes(layout, group, node=None, modifier=None):
    if group is None:
        return False
    if group.name in _LIVE_INPUTS:
        return draw_live_input_notes(layout, group, modifier, node)
    root = legacy_root(group.name, _ROOTS)
    if not root:
        return False
    from .modifier_library import GROUP_REVISION_KEY, expected_group_revision
    expected = expected_group_revision(root)
    if not expected:
        return False
    current = group.get(GROUP_REVISION_KEY)
    ports = {p.name: p.identifier for p in group.interface.items_tree
             if p.item_type == "SOCKET" and p.in_out == "INPUT"}
    lines = legacy_notice(root, current, expected, ports)
    if current == expected and root in _PORTS:
        from ..operators.spline_cloner_presets import animation_control
        from .modifier_inputs import modifier_input_entry, get_modifier_input
        values = {}
        for key in _PORTS[root]:
            if key not in ports:
                continue
            if node is not None:
                sock = node.inputs.get(key)
                if sock is None or sock.is_linked or not sock.enabled or sock.hide or sock.hide_value:
                    continue
                owner, path = node.id_data, sock.path_from_id("default_value")
                value = sock.default_value
            else:
                identifier = ports[key]
                entry = modifier_input_entry(modifier, identifier)
                if entry is not None:
                    if getattr(entry, "type", "VALUE") != "VALUE" or getattr(entry, "use_attribute", False):
                        continue
                    path = entry.path_from_id("value")
                else:
                    if modifier.get(identifier + "_use_attribute", False):
                        continue
                    import bpy
                    path = modifier.path_from_id() + '["' + bpy.utils.escape_identifier(identifier) + '"]'
                owner = modifier.id_data
                value = get_modifier_input(modifier, identifier)
            if type(value) is int and not animation_control(owner, {path: key}):
                values[key] = value
        lines.extend(bounds_notice(root, values, set()))
    for text, icon in lines:
        layout.label(text=text, icon=icon)
    return bool(lines)


def draw_compat_modifier(layout, modifier):
    return _notes(layout, getattr(modifier, "node_group", None), modifier=modifier)


def draw_compat_node(layout, context):
    from .modifier_library import GROUP_REVISION_KEY
    tree = getattr(getattr(context, "space_data", None), "edit_tree", None)
    if not tree or tree.bl_idname != "GeometryNodeTree" or tree.get(GROUP_REVISION_KEY):
        return False
    node = tree.nodes.active
    if not node or not node.select or node.bl_idname != "GeometryNodeGroup" or node.mute:
        return False
    return _notes(layout, node.node_tree, node=node)


def legacy_notice(root, revision, expected, controls):
    if not expected:
        return []
    specs = {
        "XL_克隆镜像": ("新建版本支持实例镜像", "启用实例镜像兼容"),
        "XL_克隆转矩阵": ("新建版本可保留实例矩阵", "保留实例4x4矩阵（实验）"),
        "XL_分裂实例": ("新建版本支持保留面", None),
        "XL_运动挤压": ("新建版本支持步数上限 1024", None),
        "C4D_样条_齿轮": ("新建版本支持采样上限", None),
    }
    spec = specs.get(root)
    if spec is None:
        return []
    if revision != expected:
        return [("旧版工程保留原设置", "INFO"), (spec[0], "INFO")]
    required = spec[1]
    if required is not None:
        available = controls if controls is not None else ()
        if required not in available:
            return [("缺少控件「" + required + "」", "ERROR")]
    return []


def legacy_root(name, expected_roots):
    def is_ascii_digit(ch):
        return '0' <= ch <= '9'

    def is_all_digits(text):
        if not text:
            return False
        for ch in text:
            if not is_ascii_digit(ch):
                return False
        return True

    def valid_backup_number(text):
        if not text or not is_all_digits(text):
            return False
        if text[0] == '0':
            return False
        if len(text) == 1:
            return text != '1'
        return True

    def valid_blender_suffix(digits):
        if not digits or not is_all_digits(digits):
            return False
        n = len(digits)
        if n == 3:
            return digits != '000'
        if n >= 4:
            return digits[0] != '0'
        return False

    def strip_one_suffix(text):
        dot = text.rfind('.')
        if dot >= 0:
            digits = text[dot + 1:]
            if valid_blender_suffix(digits):
                return text[:dot]
        return text

    for root in expected_roots:
        if name == root:
            return root

    base = strip_one_suffix(name)

    for root in expected_roots:
        if base == root:
            return root

    for root in expected_roots:
        plain_backup = root + " [旧版备份]"
        if base == plain_backup:
            return root
        numbered_prefix = root + " [旧版备份 "
        if base.startswith(numbered_prefix) and base.endswith("]"):
            number_text = base[len(numbered_prefix):-1]
            if valid_backup_number(number_text):
                return root

    return None


def bounds_notice(root, values, driven):
    if not isinstance(root, str):
        return []
    specs = {
        "XL_运动挤压": (("步数", 1024),),
        "C4D_样条_齿轮": (("齿数", 1000), ("数量", 5000)),
    }

    if root not in specs:
        return []

    notices = []
    for control, limit in specs[root]:
        if control in driven:
            continue
        value = values.get(control)
        if not isinstance(value, int) or isinstance(value, bool):
            continue
        if value < limit:
            continue
        if value == limit:
            message = f"{control} 已到上限（{limit}）"
            icon = "INFO"
        else:
            message = f"{control} 已超限，上限为 {limit}"
            icon = "ERROR"
        notices.append((message, icon))
    return notices


def rail_notes(rails, cyclic, eps=1e-7):
    def check_number(value):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("invalid number")
        if isinstance(value, float):
            if value != value or value == float("inf") or value == float("-inf"):
                raise ValueError("non-finite number")
        return value

    def check_point(point):
        if not isinstance(point, (list, tuple)) or len(point) != 3:
            raise ValueError("invalid point shape")
        x = check_number(point[0])
        y = check_number(point[1])
        z = check_number(point[2])
        return x, y, z

    if not isinstance(rails, (list, tuple)):
        raise ValueError("invalid rails")
    if not isinstance(cyclic, (list, tuple)):
        raise ValueError("invalid cyclic")
    if len(cyclic) != len(rails):
        raise ValueError("cyclic length mismatch")
    for flag in cyclic:
        if not isinstance(flag, bool):
            raise ValueError("cyclic must contain booleans")

    eps = check_number(eps)
    if eps < 0:
        raise ValueError("eps must be non-negative")
    from math import dist

    notes = []
    for index, rail in enumerate(rails, 1):
        if not isinstance(rail, (list, tuple)):
            raise ValueError("invalid rail")
        count = len(rail)

        if count < 2:
            for point in rail:
                check_point(point)
            notes.append((index, "点数不足"))
            continue

        x0, y0, z0 = check_point(rail[0])
        all_near_first = True
        for k in range(1, count):
            x, y, z = check_point(rail[k])
            if dist((x, y, z), (x0, y0, z0)) > eps:
                all_near_first = False

        if all_near_first:
            notes.append((index, "控制点重合"))

    return notes


def melt_inputs(values, driven):
    def has_ready_pair(switch_key, target_key):
        return (
            switch_key in values
            and target_key in values
            and switch_key not in driven
            and target_key not in driven
            and values[switch_key] is True
        )

    hints = []

    matrix_switch = "C4D相对完整矩阵兼容（实验）"
    controller = "C4D矩阵控制器"
    if has_ready_pair(matrix_switch, controller) and values[controller] is None:
        hints.append(("未指定矩阵控制器", "INFO"))

    mask_switch = "启用融化域遮罩（实验）"
    mask_attr = "融化遮罩属性"
    if has_ready_pair(mask_switch, mask_attr):
        attr = values[mask_attr]
        if isinstance(attr, str) and attr.strip() == "":
            hints.append(("未填写融化遮罩属性", "INFO"))

    return hints


def rail_snapshot(curve, max_points=4096):
    def unreadable():
        return None, None, '无法读取导轨控制点'

    try:
        splines = getattr(curve, 'splines', None)
        if splines is None:
            return unreadable()

        entries = []
        total = 0
        for spline in splines:
            if spline is None:
                return unreadable()
            spline_type = getattr(spline, 'type', None)
            if spline_type == 'POLY' or spline_type == 'NURBS':
                points = getattr(spline, 'points', None)
            elif spline_type == 'BEZIER':
                points = getattr(spline, 'bezier_points', None)
            else:
                return unreadable()
            if points is None:
                return unreadable()
            try:
                count = len(points)
            except (ReferenceError, AttributeError, TypeError):
                return unreadable()
            total += count
            if total > max_points:
                return None, None, '导轨较大，已跳过面板检查'
            entries.append((spline, points))

        rails = []
        cyclic = []
        for spline, points in entries:
            rail = []
            for point in points:
                co = point.co
                rail.append((co.x, co.y, co.z))
            rails.append(rail)
            cyclic.append(bool(getattr(spline, 'use_cyclic_u', False)))
        return rails, cyclic, ''
    except (ReferenceError, AttributeError, TypeError):
        return unreadable()


def melt_snapshot(inputs, animated):
    names = (
        "C4D相对完整矩阵兼容（实验）",
        "C4D矩阵控制器",
        "启用融化域遮罩（实验）",
        "融化遮罩属性",
    )

    def read(obj, attr):
        try:
            return True, getattr(obj, attr)
        except (AttributeError, KeyError, TypeError, RuntimeError, ReferenceError):
            return False, None

    values = {}
    driven = set()

    for name in names:
        try:
            if name not in inputs:
                continue
            if name in animated:
                driven.add(name)
                continue
            obj = inputs[name]
        except (AttributeError, KeyError, TypeError, RuntimeError, ReferenceError):
            driven.add(name)
            continue

        if obj is None:
            driven.add(name)
            continue

        try:
            is_entry = not hasattr(obj, "is_linked")
            use_attribute = getattr(obj, "use_attribute", False)
            entry_type = getattr(obj, "type", "VALUE")
        except (ReferenceError, RuntimeError, TypeError):
            driven.add(name)
            continue

        if is_entry:
            if use_attribute:
                driven.add(name)
                continue
            if entry_type == "ATTRIBUTE":
                driven.add(name)
                continue
            ok, value = read(obj, "value")
            if not ok:
                driven.add(name)
                continue
            values[name] = value
        else:
            ok, is_linked = read(obj, "is_linked")
            if not ok:
                driven.add(name)
                continue
            ok, hide_value = read(obj, "hide_value")
            if not ok:
                driven.add(name)
                continue
            ok, hide = read(obj, "hide")
            if not ok:
                driven.add(name)
                continue
            ok, enabled = read(obj, "enabled")
            if not ok:
                driven.add(name)
                continue
            if is_linked or hide_value or hide or enabled is False:
                driven.add(name)
                continue
            ok, value = read(obj, "default_value")
            if not ok:
                driven.add(name)
                continue
            values[name] = value

    return values, driven


def draw_input_notes(layout, root, inputs, animated, rail_snapshot, rail_notes, melt_snapshot, melt_inputs):
    shown = False
    if root == "XL_样条约束":
        entry = inputs.get("样条")
        if entry is None or "样条" in animated:
            return False
        if (getattr(entry, "type", None) == "ATTRIBUTE" or getattr(entry, "use_attribute", False)
                or getattr(entry, "is_linked", False) or not getattr(entry, "enabled", True)
                or getattr(entry, "hide", False) or getattr(entry, "hide_value", False)):
            return False
        try:
            obj = entry.default_value if hasattr(entry, "is_linked") else entry.value
            if obj is None or obj.type != "CURVE" or len(obj.modifiers) or obj.data is None:
                return False
            rails, flags, skip = rail_snapshot(obj.data)
            if skip:
                return False
            notes = refine_rail_notes(obj.data, rail_notes(rails, flags))
        except (AttributeError, ReferenceError, RuntimeError, ValueError, TypeError):
            return False
        if notes:
            total = len(notes)
            for note in notes[:2]:
                index, reason = note
                layout.label(text="第 {} 条样条{}".format(index, reason), icon="INFO")
            if total > 2:
                layout.label(text="另有 {} 条样条需检查".format(total - 2), icon="INFO")
            shown = True

    if root == "XL_融化":
        results = melt_inputs(*melt_snapshot(inputs, animated))
        if results:
            for item in results:
                text, icon = item
                layout.label(text=text, icon=icon)
            shown = True

    return shown


_LIVE_INPUTS = {
    'XL_样条约束': ('样条',),
    'XL_融化': ('C4D相对完整矩阵兼容（实验）','C4D矩阵控制器','启用融化域遮罩（实验）','融化遮罩属性'),
}


def draw_live_input_notes(layout, group, modifier=None, node=None):
    from .modifier_library import GROUP_REVISION_KEY, expected_group_revision
    from .modifier_inputs import modifier_input_entry
    from ..operators.spline_cloner_presets import animation_control
    if group is None or group.name not in _LIVE_INPUTS:
        return False
    root = group.name
    expected = expected_group_revision(root)
    if not expected or group.get(GROUP_REVISION_KEY) != expected:
        return False
    names = _LIVE_INPUTS[root]
    inputs, animated = {}, set()
    if node is None:
        ports = {p.name:p.identifier for p in group.interface.items_tree
                 if p.item_type == 'SOCKET' and p.in_out == 'INPUT' and p.name in names}
    for key in names:
        if node is None:
            if key not in ports:
                continue
            obj = modifier_input_entry(modifier, ports[key])
            if obj is None:
                continue
            owner, prop = modifier.id_data, 'value'
        else:
            obj = node.inputs.get(key)
            if obj is None:
                continue
            owner, prop = node.id_data, 'default_value'
            if obj.is_linked or obj.hide or obj.hide_value or not obj.enabled:
                continue
        try:
            path = obj.path_from_id(prop)
        except (TypeError, ValueError, AttributeError, ReferenceError, RuntimeError):
            continue
        if animation_control(owner, {path:key}):
            animated.add(key)
        inputs[key] = obj
    if root == "XL_样条约束" and node is not None:
        from ..operators.node_bind_rails import _guide_input_hint
        from types import SimpleNamespace
        guide = node.inputs.get("导轨曲线")
        if guide is None:
            return False
        if guide.is_linked:
            if "样条" in animated or _guide_input_hint(guide):
                return False
            class Driven:
                def __contains__(self, path):
                    return bool(animation_control(node.id_data, {path:"导轨曲线"}))
            linked = linked_rail(node, Driven())
            if linked is None or not rail_matches(node, linked):
                return False
            ptr = node.inputs.get("样条")
            if ptr is not None and (ptr.is_linked or (ptr.default_value is not None and ptr.default_value != linked)):
                return False
            inputs = {"样条":SimpleNamespace(value=linked)}
    return draw_input_notes(layout,root,inputs,animated,rail_snapshot,rail_notes,melt_snapshot,melt_inputs)


def rail_matches(node, expected):
    if expected is None:
        return False
    try:
        if getattr(expected, "type", None) != "CURVE":
            return False
    except (AttributeError, ReferenceError, RuntimeError, IndexError, ValueError, TypeError, KeyError):
        return False
    if node is None:
        return False

    _MISSING = object()

    def _get_input(name, source):
        inputs = getattr(source, "inputs", None)
        if inputs is None:
            return None
        getter = getattr(inputs, "get", None)
        if callable(getter):
            try:
                sock = getter(name)
            except (AttributeError, ReferenceError, RuntimeError, IndexError, ValueError, TypeError, KeyError):
                sock = None
            if sock is not None:
                return sock
        try:
            for sock in inputs:
                if getattr(sock, "name", None) == name:
                    return sock
        except (AttributeError, ReferenceError, RuntimeError, IndexError, ValueError, TypeError, KeyError):
            pass
        return None

    def _is_unlinked(sock):
        if sock is None:
            return False
        is_linked = getattr(sock, "is_linked", _MISSING)
        links_attr = getattr(sock, "links", _MISSING)
        if links_attr is not _MISSING:
            try:
                links = list(links_attr)
            except (AttributeError, ReferenceError, RuntimeError, IndexError, ValueError, TypeError, KeyError):
                return False
            if len(links) != 0:
                return False
            return is_linked is not True
        return is_linked is False

    rail = _get_input("导轨曲线", node)
    if rail is None:
        return False

    rail_linked = getattr(rail, "is_linked", _MISSING)
    rail_links_attr = getattr(rail, "links", _MISSING)
    if rail_links_attr is _MISSING:
        if rail_linked is False:
            return True
        return False
    try:
        rail_links = list(rail_links_attr)
    except (AttributeError, ReferenceError, RuntimeError, IndexError, ValueError, TypeError, KeyError):
        return False
    if len(rail_links) == 0:
        if rail_linked is True:
            return False
        return True
    if len(rail_links) != 1:
        return False
    if rail_linked is False:
        return False

    link = rail_links[0]
    if getattr(link, "is_valid", False) is not True:
        return False
    link_muted = getattr(link, "is_muted", _MISSING)
    if link_muted is _MISSING or link_muted is not False:
        return False

    src_node = getattr(link, "from_node", None)
    if src_node is None:
        return False

    src_mute = getattr(src_node, "mute", _MISSING)
    if src_mute is not _MISSING and src_mute:
        return False
    src_is_muted = getattr(src_node, "is_muted", _MISSING)
    if src_is_muted is not _MISSING and src_is_muted:
        return False

    bl_idname = getattr(src_node, "bl_idname", _MISSING)
    if bl_idname is not _MISSING and bl_idname is not None:
        if bl_idname != "GeometryNodeObjectInfo":
            return False
    else:
        node_type = getattr(src_node, "type", None)
        if node_type not in ("GeometryNodeObjectInfo", "OBJECT_INFO"):
            return False

    from_socket = getattr(link, "from_socket", None)
    if from_socket is None:
        return False
    identifier = getattr(from_socket, "identifier", _MISSING)
    if identifier is not _MISSING and isinstance(identifier, str) and identifier:
        if identifier != "Geometry":
            return False
    else:
        if getattr(from_socket, "name", None) != "Geometry":
            return False

    obj_input = _get_input("Object", src_node)
    if obj_input is None or not _is_unlinked(obj_input):
        return False
    obj_value = getattr(obj_input, "default_value", _MISSING)
    if obj_value is _MISSING or obj_value is None or obj_value != expected:
        return False

    as_input = _get_input("As Instance", src_node)
    if as_input is None or not _is_unlinked(as_input):
        return False
    as_value = getattr(as_input, "default_value", _MISSING)
    if as_value is not False:
        return False

    return True


def refine_rail_notes(curve, notes):
    if not notes:
        return []

    target_text = "控制点重合"
    replaced_text = "控制点重合，手柄有偏移"

    def member(obj, name):
        if isinstance(obj, dict):
            return obj[name]
        return getattr(obj, name)

    def vector3(value):
        if len(value) < 3:
            raise ValueError("vector needs xyz")
        return (value[0], value[1], value[2])

    def note_spline_index(note):
        if not isinstance(note, (tuple, list)) or len(note) != 2:
            return None
        index = note[0]
        if not isinstance(index, int) or isinstance(index, bool):
            return None
        return index

    result = list(notes)
    for pos, note in enumerate(notes):
        index = note_spline_index(note)
        if index is None or note[1] != target_text:
            continue

        try:
            splines = curve.splines
            if index < 1 or index > len(splines):
                # 编号越界：忽略该条。
                result[pos] = None
                continue
            spline = splines[index - 1]
            spline_type = member(spline, "type")
        except (AttributeError, ReferenceError, RuntimeError, IndexError, ValueError, TypeError, KeyError):
            # 对应样条不可读：忽略该条，不触碰其它条目。
            result[pos] = None
            continue

        if spline_type != "BEZIER":
            continue

        try:
            bezier_points = member(spline, "bezier_points")
            points = list(bezier_points)
        except (AttributeError, ReferenceError, RuntimeError, IndexError, ValueError, TypeError, KeyError):
            # 手柄数据不可读：忽略该条。
            result[pos] = None
            continue

        offset_found = False
        readable = True
        for point in points:
            try:
                co = vector3(member(point, "co"))
                left = vector3(member(point, "handle_left"))
                right = vector3(member(point, "handle_right"))
            except (AttributeError, ReferenceError, RuntimeError, IndexError, ValueError, TypeError, KeyError):
                readable = False
                break
            if (left[0] != co[0] or left[1] != co[1] or left[2] != co[2] or
                    right[0] != co[0] or right[1] != co[1] or right[2] != co[2]):
                offset_found = True

        if not readable:
            # 任一对应手柄不可读：忽略该条。
            result[pos] = None
        elif offset_found:
            result[pos] = (index, replaced_text)

    return [entry for entry in result if entry is not None]


def _linked_rail(node, animated):
    def _socket_ready(sock):
        if sock is None:
            return False
        if getattr(sock, "is_linked", True):
            return False
        if getattr(sock, "hide", True) or getattr(sock, "hide_value", False):
            return False
        if not getattr(sock, "enabled", True):
            return False
        if getattr(sock, "is_unavailable", False):
            return False
        path_from_id = getattr(sock, "path_from_id", None)
        if not callable(path_from_id):
            return False
        return path_from_id("default_value") not in animated

    if node is None:
        return None
    node_inputs = getattr(node, "inputs", None)
    if node_inputs is None:
        return None
    rail = node_inputs.get("导轨曲线")
    if rail is None:
        return None

    links = getattr(rail, "links", None)
    if links is None or len(links) != 1:
        return None
    link = links[0]
    if not getattr(link, "is_valid", False):
        return None
    if getattr(link, "is_muted", True):
        return None

    info = getattr(link, "from_node", None)
    from_socket = getattr(link, "from_socket", None)
    if info is None or from_socket is None:
        return None
    if getattr(info, "bl_idname", None) != "GeometryNodeObjectInfo":
        return None
    if getattr(info, "mute", True):
        return None

    info_outputs = getattr(info, "outputs", None)
    if info_outputs is None:
        return None
    geometry = info_outputs.get("Geometry")
    if geometry is None or from_socket != geometry:
        return None
    if getattr(info, "transform_space", None) != "RELATIVE":
        return None

    info_inputs = getattr(info, "inputs", None)
    if info_inputs is None:
        return None
    object_socket = info_inputs.get("Object")
    instance_socket = info_inputs.get("As Instance")
    if not _socket_ready(object_socket):
        return None
    if not _socket_ready(instance_socket):
        return None
    if getattr(instance_socket, "default_value", None) is not False:
        return None

    obj = getattr(object_socket, "default_value", None)
    if obj is None:
        return None
    if getattr(obj, "type", None) != "CURVE":
        return None
    return obj
def linked_rail(node, animated):
    try:
        return _linked_rail(node, animated)
    except (AttributeError, TypeError, RuntimeError, KeyError, ReferenceError, ValueError):
        return None
