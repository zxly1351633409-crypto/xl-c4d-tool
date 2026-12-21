"""R235 persistent spline binding written to the original mesh POINT attributes.

The R234 probe showed that a Store Named Attribute performed *inside* the geometry
evaluation cannot persist: the next edit starts from the original mesh again.  This module
writes the binding state once, from the real XL panel entry, into the object's own mesh:

  xlmt_bind_ok      INT          1 = this point is bound
  xlmt_bind_track   INT          guide spline (track) index at bind
  xlmt_bind_kind    INT          0 = uniform station factor, 1 = control-point station
  xlmt_bind_param   FLOAT        kind 0: normalised arc factor, kind 1: control-point factor
  xlmt_bind_cpidx   INT          kind 1: global control-point index in the guide
  xlmt_bind_dir     INT          kind 1: 0 = outgoing segment, 1 = incoming segment
  xlmt_bind_off     FLOAT_VECTOR R236: 0 for an on-rail point (station snap),
                                P - station for an off-rail section point (rigid section)
  xlmt_bind_t0      FLOAT_VECTOR unit rail tangent at S0 at bind
  xlmt_bind_p       FLOAT_VECTOR bind-time position (audit; the graph uses current Position)
  xlmt_bind_s0      FLOAT_VECTOR bind-time station position (audit)
  xlmt_bind_station INT          audit station index in the required chain

Binding is read-only during evaluation: editing the guide changes the sampled station and
tangent, never these attributes.  Re-running the panel entry on an object that already owns
a live current-revision modifier is an explicit rebind and is the only writer.

R240 adds one structural guard to the same contract (r240-bind-v6):

  xlmt_bind_reorder INT          1 = this point's rail was permuted at the control-point level
                                 (same point multiset, different order) after binding

The writer stores the bind-time rail point list as a mesh ID property
(xlmt_bind_rails).  check_reorder() compares the live guide against that snapshot: a plain
point edit changes the multiset and is *not* flagged, while a same-count reorder keeps the
multiset and is flagged.  The node graph multiplies (1 - xlmt_bind_reorder) into the local
gate, so the flagged rail falls back to the unchanged legacy path.  An absent attribute
(any older binding) reads as 0 and passes, exactly as before.

R244 makes the check multi-live aware: one mesh owns one snapshot, so every live XL
modifier that evaluates that mesh (several modifiers on one object, or objects sharing the
mesh data-block) is checked against the same snapshot and the written flag is the union.
Precedence is explicit: whole-rail count change (RAILS90) > per-rail point-count change
(LOCAL89) > same-count order permutation > normal follow.

The station chain is the R219 absorb chain (33 uniform factors plus every control point,
de-duplicated at 1e-9).  POLY guides only; other curve types and non-mesh targets keep the
old straight/compat path (no attributes -> the follow branch passes through).

R256 adds the FIT95/96 conflict columns without touching the payload: the branch is chosen
by the spline count and the single-rail switch, and the measured follow branch ignores
轴向 completely (模式 / 起止 / 偏移 still shape the output when the window is not the full
range).  bind_object() records those fit inputs on the *object* (xl_spline_fit_bind), and
fit_drift() compares them with the live modifier so a change after binding is reported by
the explicit check operator and the panel instead of being silently ignored.

R259 (r259-fit-v3) makes that disclosure honest on bindings that predate it.  An old
binding has no xl_spline_fit_bind record and a payload without xlmt_bind_param cannot be
mapped at all, so neither state may be rendered as "this window has no geometric effect":
the report carries bind_present, the panel prints the old-binding caveat, and the missing
parameter yields reason "mapping_unavailable" (判据不可用).  fit_disclosure() is the single
place that decides which window lines the panel shows; it never evaluates geometry and is
also used by the explicit check operator's text.

R260 (r260-fit-eval-v1) adds the per-modifier explicit evaluated check that R255 left open
for multi-live objects.  fit_eval_check() reads the guide geometry the graph really consumes
(guide_evaluated()) only when it is called from the operator, compares that geometry with
the mesh's bind-time snapshot for the *bound* guide, and reports one row per live modifier.
A modifier whose guide differs from the mesh's bound guide is reported as foreign_guide and
is never judged against another guide's payload.  The panel only displays the persisted
result, so a draw still performs no evaluation.
"""
from __future__ import annotations

import hashlib
import json
import math

import bpy
from mathutils import Vector

OK_ATTR = "xlmt_bind_ok"
TRACK_ATTR = "xlmt_bind_track"
KIND_ATTR = "xlmt_bind_kind"
PARAM_ATTR = "xlmt_bind_param"
CPIDX_ATTR = "xlmt_bind_cpidx"
DIR_ATTR = "xlmt_bind_dir"
OFF_ATTR = "xlmt_bind_off"
T0_ATTR = "xlmt_bind_t0"
P_ATTR = "xlmt_bind_p"
S0_ATTR = "xlmt_bind_s0"
STATION_ATTR = "xlmt_bind_station"
POINTS_ATTR = "xlmt_bind_points"
CP_LOCAL_ATTR = "xlmt_bind_cp_local"
RAIL_SIZE_ATTR = "xlmt_bind_rail_size"
RAIL_COUNT_ATTR = "xlmt_bind_rail_count"
REORDER_ATTR = "xlmt_bind_reorder"
RAILS_PROP = "xlmt_bind_rails"
# R253: one snapshot per guide name on the same mesh.  A rebind used to overwrite the
# single RAILS_PROP baseline, so a mesh bound to guide A lost A's baseline the moment it
# was rebound to guide B.  SNAPS_PROP keeps every guide's bind-time control-point order;
# RAILS_PROP remains the *active* (bound) guide snapshot for old readers and handlers.
SNAPS_PROP = "xlmt_bind_snaps"
# R241 FIT96: modifier input that decides whether a *single-rail* body follows its stored
# binding at the full range / zero offset.  Off by default; an explicit rebind (or the
# panel toggle) turns it on.  Multi-rail bodies follow regardless of this switch.
SINGLE_FOLLOW = "单轨使用绑定跟随（实验）"
# R256 (FIT95/96 conflict columns): the r241-bind-v7 gate picks the branch from the
# *window* inputs (start 0 / end 1 / offset 0) plus Spline Count / the single-rail
# switch.  Axis / mode / end-mode belong to the fit computation, so a body on the
# follow branch never uses them.  Record the fit-relevant inputs at bind time and let
# an explicit check compare them instead of silently ignoring a later change.
FIT_INPUT_NAMES = ("轴向", "模式", "结束模式", "起点", "终点", "偏移", "强度")
FIT_BIND_PROP = "xl_spline_fit_bind"
FIT_GATE = "r241-bind-v7"
# R256 measured which fit inputs the follow branch really consumes: only 轴向 is
# completely ignored (single-rail switch on, or more than one spline).  R258 turns the
# R257 numbers into per-window conditions instead of a blanket "participates":
#   轴向       follow never uses it.
#   模式       follow uses it only for a true sub-range: 起点 != 0 or 终点 != 1.
#              An offset alone (0/1/0.3) is still the full range, so it does not activate.
#   结束模式   follow uses it only when the mapped interval leaves [0, 1] on either end.
#              The interval comes from the bind-time per-point parameters and the live
#              window: t = 起点 + p * (终点 - 起点) + 偏移.  No geometry is evaluated.
FOLLOW_IGNORED = ("轴向",)
FIT_SCHEMA = "xl-c4d-dsh-r259-fit-v3"
FIT_EVAL_SCHEMA = "xl-c4d-dsh-r260-fit-eval-v1"
# R261: persisted per-modifier rows carry the binding generation they were computed
# against, so a later rebind of the (possibly shared) mesh cannot leave a row looking
# current.  BIND_GEN_PROP is written by bind_object() on every successful bind.
# R266: a row also carries the frame it was checked on and a digest of the guide's raw
# control points.  A dynamic row checked on another frame is prior_frame, and a row whose
# guide control points changed after the check is guide_edited; neither is presented as a
# current binding.  The row describes the check, not a live geometry guarantee.
FIT_EVAL_ROW_SCHEMA = "xl-c4d-dsh-r266-fit-eval-row-v1"
BIND_GEN_PROP = "xlmt_bind_gen"
FIT_EVAL_ROW_STATES = ("current", "prior_frame", "guide_edited", "shape_edited", "stale_binding")
WINDOW_EPS = 1e-9
REORDER_TOL = 1e-6
REV_SNAP = "r236-bind-v2"
REV_HOLD = "r237-bind-v3"
REV_POINTS = "r238-bind-v4"
REV_LOCAL = "r239-bind-v5"
REV_REORDER = "r240-bind-v6"
REV = REV_REORDER
REV_ACCEPTED = (REV_SNAP, REV_HOLD, REV_POINTS, REV_LOCAL, REV_REORDER)
SECTION_SNAP = "snap"
SECTION_HOLD = "hold"
OFF_MODE = {SECTION_SNAP: "snap_onrail_full_section_r236",
            SECTION_HOLD: "hold_foot_section_r237"}

SAMPLES = 33
CP_CAP = 8
FACTOR_DEDUP = 1e-9
STATION_EPS = 1e-9

ATTRS = (
    (OK_ATTR, "INT"),
    (TRACK_ATTR, "INT"),
    (KIND_ATTR, "INT"),
    (PARAM_ATTR, "FLOAT"),
    (CPIDX_ATTR, "INT"),
    (DIR_ATTR, "INT"),
    (OFF_ATTR, "FLOAT_VECTOR"),
    (T0_ATTR, "FLOAT_VECTOR"),
    (P_ATTR, "FLOAT_VECTOR"),
    (S0_ATTR, "FLOAT_VECTOR"),
    (STATION_ATTR, "INT"),
    (POINTS_ATTR, "INT"),
    (CP_LOCAL_ATTR, "INT"),
    (RAIL_SIZE_ATTR, "INT"),
    (RAIL_COUNT_ATTR, "INT"),
    (REORDER_ATTR, "INT"),
)


# ------------------------------------------------------------------ chain geometry
def _dist(a, b):
    return math.sqrt((float(a[0]) - float(b[0])) ** 2
                     + (float(a[1]) - float(b[1])) ** 2
                     + (float(a[2]) - float(b[2])) ** 2)


def _control_factors(pts):
    if not pts:
        return []
    if len(pts) == 1:
        return [0.0]
    segs = [_dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    total = sum(segs)
    if total <= 0:
        return [0.0] * len(pts)
    out, acc = [0.0], 0.0
    for d in segs:
        acc += d
        out.append(acc / total)
    return out


def absorb_factors(pts, n=SAMPLES, cap=CP_CAP):
    """The R219 required chain: uniform grid plus every control point, de-duplicated."""
    cps = _control_factors(pts)
    half = 0.5 / float(n - 1)
    slots = [[] for _ in range(n)]
    for c in cps:
        for i in range(n):
            base = i / float(n - 1)
            if base - half - 1e-12 <= c <= base + half + 1e-12:
                slots[i].append(c)
                break
    merged = []
    for i in range(n):
        base = i / float(n - 1)
        row = [f for f in slots[i] if abs(f - base) > FACTOR_DEDUP]
        for f in sorted([base] + row[:cap]):
            if not merged or f - merged[-1] > FACTOR_DEDUP:
                merged.append(f)
    return merged


def _sample_poly(pts, f):
    if not pts:
        return None
    if len(pts) == 1:
        return tuple(pts[0])
    segs = [_dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    total = sum(segs)
    if total <= 0:
        return tuple(pts[0])
    target = float(f) * total
    acc = 0.0
    for i, d in enumerate(segs):
        if acc + d >= target or i == len(segs) - 1:
            t = 0.0 if d == 0 else (target - acc) / d
            t = max(0.0, min(1.0, t))
            a, b = pts[i], pts[i + 1]
            return (a[0] + (b[0] - a[0]) * t,
                    a[1] + (b[1] - a[1]) * t,
                    a[2] + (b[2] - a[2]) * t)
        acc += d
    return tuple(pts[-1])


def _segment_direction(pts, seg):
    a, b = pts[seg], pts[seg + 1]
    v = (float(b[0]) - float(a[0]), float(b[1]) - float(a[1]), float(b[2]) - float(a[2]))
    n = math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2)
    if n <= 0:
        return (0.0, 0.0, 0.0)
    return (v[0] / n, v[1] / n, v[2] / n)


def _nearest_on_polyline(p, pts):
    best = (float("inf"), 0, 0.0)
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        vx, vy, vz = (float(b[0]) - a[0], float(b[1]) - a[1], float(b[2]) - a[2])
        wx, wy, wz = (float(p[0]) - a[0], float(p[1]) - a[1], float(p[2]) - a[2])
        vv = vx * vx + vy * vy + vz * vz
        t = 0.0 if vv <= 0.0 else max(0.0, min(1.0,
                                            (wx * vx + wy * vy + wz * vz) / vv))
        q = (a[0] + vx * t, a[1] + vy * t, a[2] + vz * t)
        d = _dist(p, q)
        if d < best[0]:
            best = (d, i, t)
    return best


def _segment_at_factor(pts, f):
    """(segment index, unit direction) of the segment that contains arc factor f."""
    if len(pts) < 2:
        return 0, (0.0, 0.0, 0.0)
    segs = [_dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    total = sum(segs)
    if total <= 0:
        return 0, (0.0, 0.0, 0.0)
    target = max(0.0, min(1.0, float(f))) * total
    acc = 0.0
    for i, d in enumerate(segs):
        if target <= acc + d + 1e-12 or i == len(segs) - 1:
            return i, _segment_direction(pts, i)
        acc += d
    return len(segs) - 1, _segment_direction(pts, len(segs) - 1)


# ------------------------------------------------------------------ guide access
def guide_rails(guide):
    """POLY guide rails in the guide's own space; None when unsupported."""
    if guide is None or guide.type != "CURVE" or guide.data is None:
        return None
    rails = []
    for spline in guide.data.splines:
        if spline.type != "POLY":
            return None
        pts = [(float(p.co[0]), float(p.co[1]), float(p.co[2]))
               for p in spline.points]
        if len(pts) < 2:
            return None
        rails.append(pts)
    return rails or None


def guide_runtime(guide):
    """R254: report guide evaluation inputs Python cannot read back reliably.

    The public modifier samples the guide through Object Info, i.e. the evaluated
    object (modifiers and drivers included).  In Blender 5.3 the evaluated curve
    datablock still exposes the original control points (R254 st117: a Set Position
    modifier moved the bound body by 1.6 m while guide.evaluated_get(depsgraph).data
    stayed at z=0), so check_reorder cannot honestly compare a driven guide.
    """
    out = {"modifiers": [], "object_animation": False, "data_animation": False,
           "drivers": 0, "dynamic": False}
    if guide is None or guide.type != "CURVE":
        return out
    out["modifiers"] = [m.name for m in guide.modifiers
                        if getattr(m, "show_viewport", True)]
    anim = getattr(guide, "animation_data", None)
    out["object_animation"] = bool(anim is not None
                                   and (anim.action is not None or anim.drivers))
    if anim is not None:
        try:
            out["drivers"] = len(anim.drivers)
        except (TypeError, AttributeError):
            out["drivers"] = 0
    danim = getattr(getattr(guide, "data", None), "animation_data", None)
    out["data_animation"] = bool(danim is not None
                                 and (danim.action is not None or danim.drivers))
    if danim is not None:
        try:
            out["drivers"] += len(danim.drivers)
        except (TypeError, AttributeError):
            pass
    # Shape key actions belong to Key, independently of Curve.animation_data.
    keys = getattr(getattr(guide, "data", None), "shape_keys", None)
    kanim = getattr(keys, "animation_data", None)
    if kanim is not None:
        active = bool(kanim.action is not None or kanim.drivers or kanim.nla_tracks)
        if active:
            out["data_animation"] = True
            out["drivers"] += len(kanim.drivers)
    # A live shape mix can alter Object Info without an Action or a driver.
    mixed_shape = False
    if keys is not None and len(keys.key_blocks) > 1:
        if getattr(guide, "show_only_shape_key", False):
            mixed_shape = getattr(guide, "active_shape_key_index", 0) != 0
        elif keys.use_relative:
            mixed_shape = any(not k.mute and k.value != 0.0 for k in list(keys.key_blocks)[1:])
        else:
            mixed_shape = keys.eval_time != keys.reference_key.frame
    out["shape_mix"] = mixed_shape
    out["dynamic"] = bool(out["modifiers"] or out["object_animation"]
                          or out["data_animation"] or mixed_shape)
    return out


def guide_raw_digest(guide):
    """R266: stable digest of the guide's *raw* POLY control points, no evaluation.

    The explicit check stores this digest next to its result and the panel recomputes it
    from the same raw data, so a control-point edit made after the check is visible
    without a depsgraph.  Coordinates are rounded to 1e-6 m and the digest is truncated
    to 16 hex chars: it is a change detector, not a cryptographic commitment.
    """
    rails = guide_rails(guide)
    if rails is None:
        return None
    payload = [[[round(float(c), 6) for c in point] for point in rail] for rail in rails]
    blob = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:16]


def _shape_mix_signature(guide):
    """Cheap, frame-local Key controls, independent of the raw rail digest."""
    keys = getattr(getattr(guide, "data", None), "shape_keys", None)
    if keys is None or len(keys.key_blocks) < 2:
        return ""
    flags = (keys.use_relative, keys.eval_time if not keys.use_relative else None,
             guide.active_shape_key_index if guide.show_only_shape_key else None,
             tuple((k.name, k.mute, k.value if keys.use_relative else k.frame)
                   for k in list(keys.key_blocks)[1:]))
    return hashlib.sha256(repr(flags).encode("utf8")).hexdigest()[:16]


def fit_eval_guide_digest(guide):
    """R267: the raw digest the panel can compute right now, and whether it exists.

    guide_raw_digest() returns None when the guide's raw splines are no longer POLY or a
    rail lost its points, so None means "unreadable", not "unchanged".  A row that
    recorded a digest must never be shown as current when a fresh check would refuse the
    same guide (R262 POLY gate: unsupported_guide / unsupported_evaluated_curve).
    """
    digest = guide_raw_digest(guide)
    return {"digest": digest, "readable": digest is not None, "shape_mix": _shape_mix_signature(guide)}


def guide_evaluated(guide, depsgraph=None):
    """R255: the guide geometry the XL graph actually consumes (MAIN-DSH-205/223).

    R254 found that guide.evaluated_get(dg).data and Object.to_curve() keep returning the
    original control points even while the graph follows a modifier/driver.  The real
    evaluated output is the GeometrySet curve component:

        owner  = guide.evaluated_get(dg)
        curves = owner.evaluated_geometry().curves
        xyz    = curves.attributes["position"].data[*].vector
        edges  = curves.curve_offset_data[*].value  (or spline.first_point_index)

    The geometry reference is kept until every point is copied.  No temporary curve is
    created, so nothing has to be freed.  Never call this from panel draw or from the
    depsgraph update handler: the caller decides (bind operator / explicit check only).
    """
    info = {"status": None, "rails": None, "tracks": [], "points": 0,
            "curve_type": None, "source": "evaluated_geometry"}
    if guide is None or guide.type != "CURVE":
        info["status"] = "unsupported_object"
        return info
    try:
        dg = depsgraph if depsgraph is not None else bpy.context.evaluated_depsgraph_get()
        owner = guide.evaluated_get(dg)
        geometry = owner.evaluated_geometry() if owner is not None else None
    except Exception as exc:  # noqa: BLE001 - a readback failure must not break a bind
        info["status"] = "error_%s" % type(exc).__name__
        return info
    if geometry is None:
        info["status"] = "no_geometry"
        return info
    try:
        curves = geometry.curves
    except Exception as exc:  # noqa: BLE001
        info["status"] = "error_%s" % type(exc).__name__
        return info
    if curves is None:
        info["status"] = "no_curve_geometry"
        return info
    pos = curves.attributes.get("position")
    if pos is None:
        info["status"] = "missing_position"
        return info
    try:
        xyz = [(float(p.vector[0]), float(p.vector[1]), float(p.vector[2]))
               for p in pos.data]
    except Exception as exc:  # noqa: BLE001
        info["status"] = "error_%s" % type(exc).__name__
        return info
    if not xyz:
        info["status"] = "empty"
        return info
    offsets = getattr(curves, "curve_offset_data", None)
    try:
        if offsets is not None:
            edges = [int(o.value) for o in offsets]
        else:
            edges = [int(c.first_point_index) for c in curves.curves] + [len(xyz)]
    except Exception as exc:  # noqa: BLE001
        info["status"] = "error_%s" % type(exc).__name__
        return info
    if not edges or edges[0] != 0 or edges[-1] != len(xyz):
        info["status"] = "bad_offsets"
        return info
    rails = []
    for start, end in zip(edges, edges[1:]):
        if end <= start:
            info["status"] = "empty_track"
            return info
        if end - start < 2:
            info["status"] = "short_track"
            return info
        rails.append([xyz[i] for i in range(start, end)])
    ctype = curves.attributes.get("curve_type")
    if ctype is not None:
        try:
            info["curve_type"] = [int(ctype.data[i].value) for i in range(len(ctype.data))]
        except Exception:  # noqa: BLE001 - reporting only
            info["curve_type"] = None
    info.update({"status": "evaluated", "rails": rails,
                 "tracks": [len(r) for r in rails], "points": len(xyz)})
    return info


def binding_rails_in_host_space(guide, obj, raw):
    """Guide rails expressed in the owner's local space (R242 SPACE92).

    The public modifier feeds the core through Object Info in RELATIVE space, so the
    graph samples the guide in the owner's local space.  Writing the binding from the
    guide's own space only agrees with that when inv(obj.matrix_world) @ guide.matrix_world
    is the identity.  Convert once at bind time, exactly like the graph, including parent
    transforms; the guide is never mutated.
    """
    if raw is None:
        return None
    try:
        relative = obj.matrix_world.inverted() @ guide.matrix_world
    except (ValueError, AttributeError):
        return None
    return [[tuple(relative @ Vector(pt)) for pt in spline] for spline in raw]


def guide_identifier(group):
    """The interface identifier of the public 样条 object input, or None.

    R240 resolves it by name and type instead of the old hardcoded "Socket_1"; a
    group without that input has no guide and must not be guessed.
    """
    if group is None:
        return None
    for item in group.interface.items_tree:
        if (getattr(item, "item_type", "SOCKET") == "SOCKET"
                and getattr(item, "in_out", "INPUT") == "INPUT"
                and getattr(item, "name", None) == "样条"
                and getattr(item, "socket_type", None) == "NodeSocketObject"):
            return item.identifier
    return None


def guide_from_modifier(modifier, identifier=None):
    if modifier is None or modifier.type != "NODES" or modifier.node_group is None:
        return None
    if identifier is None:
        identifier = guide_identifier(modifier.node_group)
    if identifier is None:
        return None
    entry = getattr(modifier.properties.inputs, identifier, None)
    if entry is None:
        return None
    obj = getattr(entry, "value", None)
    return obj if obj is not None and obj.type == "CURVE" else None


def set_binding_guide(modifier, guide):
    """Write the guide object input through the plugin's 5.1/5.2 adapter."""
    identifier = guide_identifier(getattr(modifier, "node_group", None))
    if identifier is None:
        return False
    from ..utils.modifier_inputs import set_modifier_input
    set_modifier_input(modifier, identifier, guide)
    return True


def single_follow_identifier(group):
    """Identifier of the FIT96 single-rail follow switch, or None on an older library."""
    if group is None:
        return None
    for item in getattr(group.interface, "items_tree", ()) or ():
        if (getattr(item, "item_type", "SOCKET") == "SOCKET"
                and getattr(item, "in_out", "INPUT") == "INPUT"
                and getattr(item, "name", None) == SINGLE_FOLLOW):
            return item.identifier
    return None


def get_single_follow(modifier):
    """Current single-rail follow switch, or None when the modifier has no such input."""
    if isinstance(modifier, bpy.types.GeometryNodeGroup):
        return bool(modifier.inputs["单轨使用绑定跟随（实验）"].default_value)
    identifier = single_follow_identifier(getattr(modifier, "node_group", None))
    if identifier is None:
        return None
    from ..utils.modifier_inputs import get_modifier_input
    value = get_modifier_input(modifier, identifier, None)
    return None if value is None else bool(value)


def set_single_follow(modifier, value):
    """Write the FIT96 switch; returns True when the input exists and was written."""
    identifier = single_follow_identifier(getattr(modifier, "node_group", None))
    if identifier is None:
        return False
    from ..utils.modifier_inputs import set_modifier_input
    set_modifier_input(modifier, identifier, bool(value))
    return True


# ------------------------------------------------------------------ R256 fit branch
def fit_inputs(modifier):
    """Read the fit-relevant modifier inputs by interface name (JSON-safe values)."""
    if isinstance(modifier, bpy.types.GeometryNodeGroup):
        return {k: _plain(modifier.inputs[k].default_value) for k in FIT_INPUT_NAMES}
    out = {}
    group = getattr(modifier, "node_group", None)
    if group is None:
        return out
    from ..utils.modifier_inputs import get_modifier_input
    for item in getattr(group.interface, "items_tree", ()) or ():
        if (getattr(item, "item_type", "SOCKET") == "SOCKET"
                and getattr(item, "in_out", "INPUT") == "INPUT"
                and getattr(item, "name", None) in FIT_INPUT_NAMES):
            try:
                value = get_modifier_input(modifier, item.identifier, None)
            except Exception:
                value = None
            out[str(item.name)] = None if value is None else _plain(value)
    return out


def _fit_number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _fmt_number(value):
    """Compact number for the panel/operator text (full precision stays in the fields)."""
    try:
        return ("%.6f" % float(value)).rstrip("0").rstrip(".") or "0"
    except (TypeError, ValueError):
        return "?"


def binding_present(mesh):
    """Cheap 'this mesh carries an accepted binding payload' test (no value copies).

    fit_drift() needs it to tell an *old binding* (payload present, no fit record) from a
    body that was never bound: both have no fit record, but only the first may be reported
    as an old binding.  Only the attribute length and the revision prop are read, so a
    panel draw can call this.
    """
    if mesh is None:
        return False
    ok = mesh.attributes.get(OK_ATTR)
    if ok is None or len(ok.data) != len(getattr(mesh, "vertices", ())):
        return False
    return mesh.get("xlmt_bind_rev") in REV_ACCEPTED


def bound_param_span(obj):
    """(min, max, point count) of xlmt_bind_param over the bound points, or None.

    The attribute is the bind-time contract written by bind_object().  An old binding that
    predates it, or an unbound mesh, returns None: the end-mode condition is then reported
    as unavailable instead of guessed.  Only the object's own mesh attributes are read --
    no evaluated geometry, so a panel draw or a handler may call this.
    """
    mesh = getattr(obj, "data", None)
    if mesh is None:
        return None
    try:
        ok = mesh.attributes.get(OK_ATTR)
        param = mesh.attributes.get(PARAM_ATTR)
        if ok is None or param is None:
            return None
        count = len(param.data)
        if len(ok.data) != count:
            return None
        values = [float(param.data[i].value) for i in range(count)
                  if int(ok.data[i].value)]
    except (AttributeError, TypeError, RuntimeError, IndexError):
        return None
    if not values:
        return None
    return {"min": min(values), "max": max(values), "points": len(values)}


def mapped_window(obj, fit=None):
    """Mapped parameter interval of the live window for one body.

    t = 起点 + p * (终点 - 起点) + 偏移, with p spanning the bind-time per-point parameters.
    "participates" is the R257 end-mode truth: the interval leaves [0, 1] on either end.
    """
    fit = fit or {}
    start = _fit_number(fit.get("起点"))
    end = _fit_number(fit.get("终点"))
    offset = _fit_number(fit.get("偏移"))
    span = bound_param_span(obj)
    out = {"source": "xlmt_bind_param" if span is not None else "unavailable",
           "start": start, "end": end, "offset": offset,
           "formula": "t = start + p * (end - start) + offset"}
    if span is None or start is None or end is None or offset is None:
        out.update({"p_min": None, "p_max": None, "min": None, "max": None,
                    "within": None, "participates": False,
                    "reason": "mapping_unavailable"})
        return out
    low = start + span["min"] * (end - start) + offset
    high = start + span["max"] * (end - start) + offset
    if low > high:
        low, high = high, low
    outside = bool(low < -WINDOW_EPS or high > 1.0 + WINDOW_EPS)
    out.update({"p_min": span["min"], "p_max": span["max"],
                "min": low, "max": high,
                "within": not outside, "participates": outside,
                "reason": "mapped_interval_outside_0_1" if outside
                          else "mapped_interval_inside_0_1"})
    return out


def follow_window_effects(obj, fit=None, branch="follow"):
    """R258 conditional disclosure for the current window (read-only, no evaluation).

    Returns one record per fit input that the follow branch is known to gate:
    axis (never), mode (true sub-range only) and end mode (mapped interval leaves [0, 1]).
    On the fit branch every input participates, so the conditions are reported as such.
    """
    fit = fit or {}
    start = _fit_number(fit.get("起点"))
    end = _fit_number(fit.get("终点"))
    subrange = bool(start is not None and end is not None
                    and (start != 0.0 or end != 1.0))
    mapping = mapped_window(obj, fit)
    follow = (branch == "follow")
    if follow:
        axis_ok = False
        mode_ok = subrange
    else:
        axis_ok = True
        mode_ok = True
    # R258 measured correction: the mapped-window gate on 结束模式 is shared by both
    # branches.  R257's sfit/sunb column is 0.0 inside [0,1] and 0.7865/1.3108/0.5243 at
    # offset03/beyond/before, exactly like the follow bodies; only 模式 is branch-specific.
    end_ok = bool(mapping.get("participates"))
    edge = []
    if start is not None and start != 0.0:
        edge.append("起点 %s≠0" % _fmt_number(start))
    if end is not None and end != 1.0:
        edge.append("终点 %s≠1" % _fmt_number(end))
    interval = ("[%s, %s]" % (_fmt_number(mapping.get("min")),
                              _fmt_number(mapping.get("max")))
                if mapping.get("min") is not None else "不可用")
    end_note = (("结束模式仍参与该窗口（映射区间 %s 离开 [0,1]）；延伸↔限制仍改变输出"
                 % interval) if end_ok else
                ("结束模式在本窗口无几何作用（映射区间 %s ⊂ [0,1]）；改结束模式不改变输出"
                 % interval if mapping.get("min") is not None else
                 "结束模式判据不可用（缺少绑定时 xlmt_bind_param）"))
    if not follow:
        notes = {"轴向": "适配档使用轴向",
                 "模式": "适配档使用模式（不走跟随窗口判据）",
                 "结束模式": end_note}
    else:
        notes = {
            "轴向": "跟随档永远不使用轴向；改轴向不改变该窗口输出",
            "模式": ("模式仍参与该窗口（%s，真子范围）；保持长度↔适配样条仍改变输出"
                     % "、".join(edge)) if mode_ok else
                    ("模式在本窗口不参与（起点 0、终点 1 全范围）；改模式不改变该窗口输出"
                     if start is not None else "模式判据不可用（窗口参数缺失）"),
            "结束模式": end_note,
        }
    return {"schema": FIT_SCHEMA, "branch": "follow" if follow else "fit",
            "axis": {"participates": axis_ok,
                     "condition": "follow_always_unused" if follow else "fit_uses"},
            "mode": {"participates": mode_ok,
                     "condition": ("follow_true_subrange" if subrange
                                   else "follow_full_range_window_inactive")
                                  if follow else "fit_uses",
                     "start": start, "end": end},
            "end_mode": {"participates": end_ok,
                         "condition": mapping.get("reason"),
                         "mapping": mapping},
            "mapping": mapping, "notes": notes}


def fit_condition_text(report):
    """Short per-window phrases for one fit_drift() report (R259, no bpy reads).

    The panel and the explicit check operator share this wording so a missing payload is
    always called an unavailable criterion and never "no geometric effect".
    """
    report = report or {}
    effects = report.get("effects") or {}
    mapping = effects.get("mapping") or {}
    follow = (report.get("branch") == "follow")
    out = {"branch": "跟随档" if follow else "适配档",
           "axis": "轴向不使用" if follow else "轴向参与",
           "mode": ("模式参与该窗口" if (effects.get("mode") or {}).get("participates")
                    else "模式本窗口不参与"),
           "mapping": None, "mapping_exact": None, "end_mode": None}
    if mapping.get("min") is None:
        out["mapping"] = "映射区间不可用"
        out["end_mode"] = "结束模式判据不可用（缺绑定时 xlmt_bind_param）"
    else:
        out["mapping"] = "映射区间 [%s, %s]" % (_fmt_number(mapping.get("min")),
                                                _fmt_number(mapping.get("max")))
        out["mapping_exact"] = [float(mapping.get("min")), float(mapping.get("max"))]
        out["end_mode"] = ("结束模式参与该窗口"
                           if (effects.get("end_mode") or {}).get("participates")
                           else "结束模式本窗口无几何作用")
    if not follow:
        out["mode"] = "模式参与（适配档）"
    out["line"] = "；".join(part for part in
                            (out["mode"], out["mapping"], out["end_mode"]) if part)
    return out


def fit_disclosure(report):
    """Panel view of one fit_drift() report (R259).

    Returns the lines the panel may print: the old-binding caveat (no bind-time fit
    record), the header and one row per condition that is relevant to this window.
    A report whose mapped interval is unavailable always shows the 结束模式 row, so the
    missing xlmt_bind_param is stated as "criterion unavailable" instead of the panel
    silently claiming the window has no effect.
    """
    report = report or {}
    effects = report.get("effects") or {}
    mapping = effects.get("mapping") or {}
    notes = report.get("notes") or {}
    ignored = report.get("ignored") or []
    drifted = [name for name in ("轴向", "模式", "结束模式")
               if name in (report.get("drifted") or [])]
    old = bool(report.get("status") == "no_bind_snapshot")
    if report.get("status") == "unbound":
        # A never-bound body is reported by the panel's own "尚未持久绑定" row; it has no
        # window criterion at all, so this block must stay hidden.
        return {"visible": False, "old_binding": False, "mapping_unavailable": False,
                "names": [], "rows": [], "caveat": None,
                "header": "未绑定", "line": ""}
    param_missing = (mapping.get("min") is None)
    names = list(drifted)
    if old:
        for name in ("模式", "结束模式"):
            if name not in names:
                names.append(name)
    if param_missing and "结束模式" not in names:
        names.append("结束模式")
    rows = [{"name": name, "note": notes[name], "ignored": name in ignored}
            for name in names if notes.get(name)]
    return {"visible": bool(drifted) or old or param_missing,
            "old_binding": old, "mapping_unavailable": param_missing,
            "names": names, "rows": rows,
            "caveat": ("旧绑定无适配快照（xl_spline_fit_bind 缺失）：只能按该窗口判定，"
                       "无法列出绑定后改过的参数" if old else None),
            "header": "%s·该窗口" % ("跟随档" if report.get("branch") == "follow"
                                     else "适配档"),
            "line": fit_condition_text(report)["line"]}


def fit_branch(modifier, guide=None):
    """Which branch the r241-bind-v7 gate selects for this modifier right now.

    Measured contract (R256): the graph follows the stored binding when the guide has
    more than one spline, or when the single-rail switch is on.  The window inputs do
    not change the branch (a single-rail body with the switch on stays on follow at a
    non-default window).  Nothing is evaluated here: only interface values and the
    guide's own spline count are read, so a panel draw can call this.
    """
    if guide is None:
        guide = guide_from_modifier(modifier)
    fit = fit_inputs(modifier)
    start = _fit_number(fit.get("起点"))
    end = _fit_number(fit.get("终点"))
    offset = _fit_number(fit.get("偏移"))
    switch = get_single_follow(modifier)
    rails = guide_rails(guide) if guide is not None else None
    count = len(rails) if rails else 0
    window_default = (start is not None and end is not None and offset is not None
                      and start == 0.0 and end == 1.0 and offset == 0.0)
    # R241/R256: the branch is decided by the spline count and the single-rail switch
    # only.  R256 measured that a single-rail body with the switch on stays on the
    # follow branch at a non-default window as well (axis 0.0 at 0/1/0 and at
    # 0.2/0.7/0.3), so the window inputs must not be part of the branch decision.
    follow = bool((count > 1) or bool(switch))
    return {"gate": FIT_GATE, "branch": "follow" if follow else "fit",
            "follow": follow, "window_default": window_default,
            "window": {"start": start, "end": end, "offset": offset},
            "rails": count, "single_follow": switch, "fit": fit}


def record_fit_bind(obj, modifier, guide=None, source=None):
    """Write the bind-time fit inputs on the *object* (never in the mesh payload)."""
    info = fit_branch(modifier, guide)
    row = {"gate": FIT_GATE, "fit": info["fit"], "branch": info["branch"],
           "rails": info["rails"], "single_follow": info["single_follow"],
           "window_default": info["window_default"],
           "frame": int(getattr(bpy.context.scene, "frame_current", 0) or 0)}
    if source:
        row["source"] = str(source)
    try:
        obj[FIT_BIND_PROP] = json.dumps(row, sort_keys=True, separators=(",", ":"))
    except (AttributeError, TypeError, RuntimeError):
        return {"recorded": False, "row": row}
    return {"recorded": True, "row": row}


def fit_bind_snapshot(obj):
    """Bind-time fit record of one object, or None when it has none."""
    raw = None
    try:
        raw = obj.get(FIT_BIND_PROP) if obj is not None else None
    except (AttributeError, TypeError, RuntimeError):
        return None
    if not raw:
        return None
    try:
        row = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return row if isinstance(row, dict) else None


def fit_drift(obj, modifier=None, guide=None):
    """Compare the live fit inputs with the bind-time record for one modifier.

    R256 FIT95/96 conflict columns: a follow body ignores axis / mode / end-mode, so a
    change of those inputs after binding must be reported, not silently swallowed.
    """
    from .modifier_library import live_spline_modifiers
    out = {"schema": FIT_SCHEMA,
           "object": getattr(obj, "name", None)}
    if modifier is None:
        live = live_spline_modifiers(obj)
        modifier = live[0] if len(live) == 1 else None
    out["modifier"] = getattr(modifier, "name", None)
    if modifier is None:
        out["status"] = "no_modifier"
        out["drifted"] = []
        out["ignored"] = []
        return out
    if guide is None:
        guide = guide_from_modifier(modifier)
    out["guide"] = getattr(guide, "name", None)
    now = fit_branch(modifier, guide)
    out["branch"] = now["branch"]
    out["now"] = now["fit"]
    out["rails"] = now["rails"]
    out["single_follow"] = now["single_follow"]
    out["window_default"] = now["window_default"]
    snap = fit_bind_snapshot(obj)
    out["bind_present"] = snap is not None
    out["bound"] = binding_present(getattr(obj, "data", None))
    bind_fit = (snap or {}).get("fit") or {}
    out["bind"] = bind_fit or None
    out["bind_branch"] = (snap or {}).get("branch")
    out["bind_rails"] = (snap or {}).get("rails")
    drifted = [name for name in FIT_INPUT_NAMES
               if name in now["fit"] and name in bind_fit
               and now["fit"][name] != bind_fit[name]]
    out["drifted"] = drifted
    # R258: per-window disclosure.  A changed input is "ignored" only when this window
    # provably does not use it (axis always on follow; mode at the full range; end mode
    # when the mapped interval stays inside [0, 1]); otherwise it still participates.
    effects = follow_window_effects(obj, now["fit"], now["branch"])
    out["effects"] = effects
    out["notes"] = dict(effects.get("notes") or {})
    if snap is not None:
        out["ignored"] = [name for name in drifted
                          if not _fit_effect(effects, name)["participates"]]
        out["used"] = [name for name in drifted if name not in out["ignored"]]
    else:
        out["ignored"] = []
        out["used"] = []
    if snap is None:
        # An old binding has a payload but predates xl_spline_fit_bind; a body that was
        # never bound has neither and must not be called an old binding.
        out["status"] = "no_bind_snapshot" if out["bound"] else "unbound"
    else:
        out["status"] = "drift" if drifted else "ok"
    return out


def _fit_effect(effects, name):
    """Effect record for one fit input on the current branch."""
    if name == "轴向":
        return effects.get("axis") or {"participates": True}
    if name == "模式":
        return effects.get("mode") or {"participates": True}
    if name == "结束模式":
        return effects.get("end_mode") or {"participates": True}
    return {"participates": True}


# ------------------------------------------------------------------ binding writer
def _remove_attrs(mesh):
    for name, _dtype in ATTRS:
        attr = mesh.attributes.get(name)
        if attr is not None:
            mesh.attributes.remove(attr)


def _ensure_attr(mesh, name, dtype):
    attr = mesh.attributes.get(name)
    if attr is not None and (attr.data_type != dtype or attr.domain != "POINT"):
        mesh.attributes.remove(attr)
        attr = None
    if attr is None:
        attr = mesh.attributes.new(name=name, type=dtype, domain="POINT")
    return attr


def _claim_own_mesh(obj):
    """R278: give *obj* its own mesh before a binding is written on it.

    One mesh owns one persistent binding (attributes, payload, per-guide snapshots,
    generation).  If several objects share the datablock, writing the binding here would
    silently rebind every owner.  R235-R277 copied only after the already-bound fast
    path, so a shared mesh that already carried a binding could return already_bound and
    leave every owner on one binding.  Claim first, then decide.
    """
    mesh = obj.data if obj is not None else None
    if mesh is None:
        return None, False
    if mesh.users > 1:
        obj.data = mesh.copy()
        return obj.data, True
    return mesh, False


def _bound_guide_matches(mesh, guide):
    """R278: already_bound is only valid for the guide the mesh is actually bound to."""
    if mesh.get("xlmt_bind_has_owner"):
        return guide is not None and mesh.get("_xl_rail_owner") == guide
    bound = str(mesh.get("xlmt_bind_guide") or "")
    wanted = str(getattr(guide, "name", "") or "")
    return bool(bound) and bound == wanted


# ------------------------------------------------------------------ R253 guide snapshots

def _bind_raw_state(snapshot, runtime, checked_digest):
    # Only use raw controls captured at bind, never a later evaluated or backfilled rail.
    if runtime.get("data_animation") or snapshot.get("raw_animated"):
        return "animated"
    old = snapshot.get("bind_raw_digest")
    if old is None:
        return "legacy"
    if not isinstance(old, str) or len(old)!=16 or any(ch not in "0123456789abcdef" for ch in old):
        return "unreadable"
    if not checked_digest:
        return "unreadable"
    return "same" if checked_digest == old else "changed"

def _bind_raw_marker(guide, runtime):
    if not runtime.get("dynamic"):
        return None, False
    if runtime.get("data_animation"):
        return None, True
    return guide_raw_digest(guide), False

def _snap_payload(rails, tol=REORDER_TOL, source=None, bind_raw_digest=None, raw_animated=False):
    """JSON-safe bind-time rail order for one guide (guide-local space).

    R255: source is only written for a driven guide, so every static snapshot keeps the
    exact R240-R254 bytes ("source" absent) and old files stay readable.
    """
    snap = {"space": "guide_local", "tol": tol,
            "rails": [[[float(c) for c in p] for p in rail] for rail in rails]}
    if source:
        snap["source"] = str(source)
        if raw_animated:
            snap["raw_animated"] = True
        elif bind_raw_digest:
            snap["bind_raw_digest"] = bind_raw_digest
    return snap


def _read_snaps(mesh):
    """All per-guide snapshots on a mesh; tolerant of old files and bad JSON."""
    raw = mesh.get(SNAPS_PROP)
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_snaps(mesh, snaps):
    mesh[SNAPS_PROP] = json.dumps(snaps, separators=(",", ":"), sort_keys=True)


def _store_guide_snapshot(mesh, guide_name, rails, tol=REORDER_TOL, source=None, bind_raw_digest=None, raw_animated=False):
    """Add/replace one guide's snapshot without dropping any other guide's."""
    if not guide_name:
        return {}
    snaps = _read_snaps(mesh)
    snaps[str(guide_name)] = _snap_payload(rails, tol, source, bind_raw_digest, raw_animated)
    _write_snaps(mesh, snaps)
    return snaps


LEGACY_REBASE_SCHEMA = "xl-c4d-dsh-r278-legacy-rebase-v1"


def _legacy_payload_rails(payload):
    """Shape check for a stored rails payload; None when it cannot be used."""
    if not isinstance(payload, dict):
        return None
    rails = payload.get("rails")
    if not isinstance(rails, list) or not rails:
        return None
    out = []
    for rail in rails:
        if not isinstance(rail, list) or len(rail) < 2:
            return None
        points = []
        for point in rail:
            if not isinstance(point, (list, tuple)) or len(point) != 3:
                return None
            try:
                vals = [float(c) for c in point]
            except (TypeError, ValueError):
                return None
            if not all(math.isfinite(v) for v in vals):
                return None
            points.append(vals)
        out.append(points)
    return out


def rebaseline_legacy_snapshot(mesh, guide, frame=None):
    """R278: explicit rebaseline of a legacy driven binding (MAIN-DSH-396 follow-up).

    A binding written by R255-R277 for a driven guide stores the evaluated rails and a
    bind_raw_digest.  When the digest is absent (a file saved by an intermediate build)
    the panel can only say "缺少绑定时的控制点记录".  The bind-time raw points cannot be
    recovered without guessing, so this function never runs automatically: an explicit
    operator calls it and adopts the guide's *current* raw points as the baseline while
    recording that the original bind-time points are unknown.

    Writes the active per-guide snapshot (and the legacy xlmt_bind_rails alias when it is
    the same payload); every rail, tolerance and source stays byte-for-byte.
    """
    rep = {"schema": LEGACY_REBASE_SCHEMA, "status": None,
           "guide": getattr(guide, "name", None),
           "frame": int(frame) if frame is not None else None, "wrote": False}
    if mesh is None:
        rep["status"] = "unsupported_mesh"
        return rep
    bound_guide = str(mesh.get("xlmt_bind_guide") or "")
    rep["bound_guide"] = bound_guide or None
    wanted = str(getattr(guide, "name", "") or "")
    if not bound_guide or not wanted or not _bound_guide_matches(mesh, guide):
        rep["status"] = "guide_mismatch"
        return rep
    snaps = _read_snaps(mesh)
    entry = snaps.get(bound_guide)
    if not isinstance(entry, dict) or not entry.get("rails"):
        rep["status"] = "no_snapshot"
        return rep
    rails = _legacy_payload_rails(entry)
    if rails is None:
        rep["status"] = "unreadable_snapshot"
        return rep
    if entry.get("raw_animated"):
        rep["status"] = "raw_animated"
        return rep
    if entry.get("bind_raw_digest"):
        rep["status"] = ("already_rebased" if entry.get("legacy_rebased")
                         else "not_legacy")
        return rep
    if str(entry.get("source") or "") != "evaluated_geometry":
        rep["status"] = "not_legacy"
        return rep
    digest = guide_raw_digest(guide)
    if not digest:
        rep["status"] = "guide_unreadable"
        return rep
    updated = dict(entry)
    updated["bind_raw_digest"] = digest
    updated["legacy_rebased"] = True
    updated["legacy_rebased_frame"] = int(frame) if frame is not None else 0
    updated["legacy_rebased_note"] = "原始绑定时的控制点未知；以迁移时原始点为基线"
    snaps[bound_guide] = updated
    _write_snaps(mesh, snaps)
    rep["digest"] = digest
    rep["rails"] = [len(rail) for rail in rails]
    # Keep the legacy single-payload alias in step when it is the same active guide.
    alias_updated = False
    legacy_raw = mesh.get(RAILS_PROP)
    if legacy_raw:
        try:
            alias = json.loads(legacy_raw)
        except (TypeError, ValueError):
            alias = None
        if (isinstance(alias, dict) and alias.get("rails")
                and str(alias.get("source") or "") == "evaluated_geometry"
                and not alias.get("bind_raw_digest")):
            alias = dict(alias)
            alias.update({key: updated[key] for key in
                          ("bind_raw_digest", "legacy_rebased",
                           "legacy_rebased_frame", "legacy_rebased_note")})
            mesh[RAILS_PROP] = json.dumps(alias, separators=(",", ":"))
            alias_updated = True
    rep["alias_updated"] = alias_updated
    rep["wrote"] = True
    rep["status"] = "rebased"
    return rep


def binding_integrity(mesh):
    if mesh is None:
        return ("unbound", ())
    rev = mesh.get("xlmt_bind_rev")
    if rev not in REV_ACCEPTED:
        return ("unbound", ())
    if rev != REV_REORDER:
        return ("legacy", ())

    n = len(mesh.vertices)
    count = mesh.get("xlmt_bind_points")
    if (not isinstance(count, int) or isinstance(count, bool)
            or count < 0 or count != n):
        return ("stale_count", ())

    attributes = mesh.attributes
    bad = []
    for name, data_type in ATTRS:
        attr = attributes.get(name)
        if attr is None:
            bad.append(name)
            continue
        if (attr.data_type != data_type
                or attr.domain != "POINT"
                or len(attr.data) != n):
            bad.append(name)
    if bad:
        return ("incomplete", tuple(bad))
    return ("ok", ())


def bind_object(obj, modifier, group, guide=None, force=False, source="panel",
                section_mode=SECTION_SNAP, single_follow=None, fit_node=None):
    """Write (or with force=True rewrite) the binding attributes on *obj*'s own mesh.

    section_mode is the explicit R237 switch.  "snap" (default) keeps the R236
    contract: an on-rail point stores a zero offset and lands on its required station,
    an off-rail section point stores P - nearest station.  "hold" keeps the same
    on-rail behaviour but anchors a section point at its own perpendicular foot:
    kind 0 with the foot's normalised arc factor, the segment start as cpidx, and
    P - foot as the offset.  With an unchanged guide both reproduce the input; the
    difference is which local frame carries the section when the rail is edited.

    single_follow is the R241 FIT96 switch: None leaves the modifier input untouched
    (first bind -> library default off), True/False writes it on the same modifier.
    """
    section_mode = str(section_mode or SECTION_SNAP).lower()
    if section_mode not in (SECTION_SNAP, SECTION_HOLD):
        section_mode = SECTION_SNAP
    rep = {"schema": "xl-c4d-dsh-r237-bind-v2", "source": source,
           "object": getattr(obj, "name", None), "force": bool(force),
           "section_mode": section_mode}
    if obj is None or obj.type != "MESH" or obj.data is None:
        rep["status"] = "unsupported_object"
        return rep
    if modifier is None or modifier.type != "NODES" or modifier.node_group is None:
        rep["status"] = "no_modifier"
        return rep
    if guide is None:
        guide = guide_from_modifier(modifier)
    rep["guide"] = getattr(guide, "name", None)
    if guide is None:
        rep["status"] = "no_guide"
        return rep
    runtime = guide_runtime(guide)
    rails_source = "control_points"
    eval_info = None
    raw_rails = guide_rails(guide)
    if raw_rails is not None and runtime["dynamic"]:
        # R255: the graph samples the *evaluated* guide through Object Info.  Binding from
        # the original control points while the guide is moved by a modifier/driver writes
        # offsets against geometry the graph never sees (measured: 1.6 m double offset).
        # Read the same GeometrySet the graph consumes; fall back to control points and
        # record why when that readback is not usable (e.g. an empty modifier output).
        eval_info = guide_evaluated(guide)
        if eval_info.get("rails") is not None:
            raw_rails = eval_info["rails"]
            rails_source = "evaluated_geometry"
    rails = binding_rails_in_host_space(guide, obj, raw_rails)
    if rails is None:
        rep["status"] = "unsupported_guide"
        return rep
    rep["guide_dynamic"] = runtime
    rep["rails_source"] = rails_source
    if eval_info is not None:
        rep["evaluated_status"] = eval_info.get("status")
        rep["evaluated_tracks"] = eval_info.get("tracks")
    rep["binding_space"] = "host_local"
    rep["guide_matrix_world"] = [list(row) for row in guide.matrix_world]
    rep["object_matrix_world"] = [list(row) for row in obj.matrix_world]
    if not force and _bound_guide_matches(obj.data, guide):
        status, bad = binding_integrity(obj.data)
        if status in ("stale_count", "incomplete"):
            rep.update(status=status, bad_attrs=list(bad), points=len(obj.data.vertices))
            return rep
    mesh, copied = _claim_own_mesh(obj)
    rep["mesh_copied_for_single_user"] = copied
    if not force:
        attr = mesh.attributes.get(OK_ATTR)
        if (attr is not None and len(attr.data) == len(mesh.vertices)
                and mesh.get("xlmt_bind_rev") in REV_ACCEPTED
                and mesh.get("xlmt_bind_section_mode", SECTION_SNAP) == section_mode
                and _bound_guide_matches(mesh, guide)):
            rep["status"] = "already_bound"
            rep["points"] = len(mesh.vertices)
            return rep
    _remove_attrs(mesh)

    n_points = len(mesh.vertices)
    ok_a = _ensure_attr(mesh, OK_ATTR, "INT")
    track_a = _ensure_attr(mesh, TRACK_ATTR, "INT")
    kind_a = _ensure_attr(mesh, KIND_ATTR, "INT")
    param_a = _ensure_attr(mesh, PARAM_ATTR, "FLOAT")
    cpidx_a = _ensure_attr(mesh, CPIDX_ATTR, "INT")
    dir_a = _ensure_attr(mesh, DIR_ATTR, "INT")
    off_a = _ensure_attr(mesh, OFF_ATTR, "FLOAT_VECTOR")
    t0_a = _ensure_attr(mesh, T0_ATTR, "FLOAT_VECTOR")
    p_a = _ensure_attr(mesh, P_ATTR, "FLOAT_VECTOR")
    s0_a = _ensure_attr(mesh, S0_ATTR, "FLOAT_VECTOR")
    station_a = _ensure_attr(mesh, STATION_ATTR, "INT")
    points_a = _ensure_attr(mesh, POINTS_ATTR, "INT")
    cp_local_a = _ensure_attr(mesh, CP_LOCAL_ATTR, "INT")
    rail_size_a = _ensure_attr(mesh, RAIL_SIZE_ATTR, "INT")
    rail_count_a = _ensure_attr(mesh, RAIL_COUNT_ATTR, "INT")
    reorder_a = _ensure_attr(mesh, REORDER_ATTR, "INT")

    chains = [absorb_factors(rail) for rail in rails]
    cps = [_control_factors(rail) for rail in rails]
    bases = []
    acc = 0
    for rail in rails:
        bases.append(acc)
        acc += len(rail)
    counts = {"ok": 0, "kind0": 0, "kind1": 0, "tracks": {}, "max_off": 0.0,
              "max_station_dist": 0.0, "max_foot_dist": 0.0, "unsupported": 0}
    for i, vertex in enumerate(mesh.vertices):
        p = (float(vertex.co[0]), float(vertex.co[1]), float(vertex.co[2]))
        best = (float("inf"), -1, 0, 0.0, None)
        for k, rail in enumerate(rails):
            d, seg, t = _nearest_on_polyline(p, rail)
            if d < best[0]:
                best = (d, k, seg, t, rail)
        dist_rail, track, seg, t, rail = best
        if track < 0:
            ok_a.data[i].value = 0
            counts["unsupported"] += 1
            continue
        # R236 hybrid: an on-rail point (foot distance <= 1e-5) stores a zero offset and
        # therefore lands exactly on its required station; an off-rail section point
        # stores P - station, so with the unchanged guide it reproduces its exact bind
        # position and keeps its cross-section.  R235 stored P - station for every point,
        # which preserved the along-rail residual (up to half a station gap) and broke
        # R219 station placement on the 745-point gate.
        fa, fb = rail[seg], rail[seg + 1]
        foot = (fa[0] + (fb[0] - fa[0]) * t,
                fa[1] + (fb[1] - fa[1]) * t,
                fa[2] + (fb[2] - fa[2]) * t)
        on_rail = dist_rail <= 1e-5
        factors = chains[track]
        sd, si, s0 = float("inf"), -1, None
        for idx, u in enumerate(factors):
            s = _sample_poly(rail, u)
            d = _dist(p, s)
            if d < sd:
                sd, si, s0 = d, idx, s
        if on_rail or section_mode == SECTION_SNAP:
            cp_index = -1
            for j, u in enumerate(cps[track]):
                if abs(u - factors[si]) <= STATION_EPS:
                    cp_index = j
                    break
            if cp_index >= 0:
                kind = 1
                param = float(cps[track][cp_index])
                if cp_index < len(rail) - 1:
                    direction = _segment_direction(rail, cp_index)
                    dirflag = 0
                else:
                    direction = _segment_direction(rail, cp_index - 1)
                    dirflag = 1
                cpidx = bases[track] + cp_index
                local_cp = cp_index
                counts["kind1"] += 1
            else:
                kind = 0
                param = float(factors[si])
                seg0, direction = _segment_at_factor(rail, param)
                dirflag = 0
                # the segment start is stored in the same global control-point index
                # that kind 1 uses, so the evaluation derives the segment tangent
                # from the live control points instead of a sampled curve tangent.
                cpidx = bases[track] + seg0
                local_cp = seg0
                counts["kind0"] += 1
            if on_rail:
                off = (0.0, 0.0, 0.0)
                counts["on_rail_snap"] = counts.get("on_rail_snap", 0) + 1
            else:
                off = (p[0] - s0[0], p[1] - s0[1], p[2] - s0[2])
        else:
            # R237 hold: anchor the section at its own foot, not at the nearest
            # required station.  The foot's normalised arc factor is what the live
            # Sample Curve reads, so an unchanged rail reproduces the point exactly.
            seg_len = _dist(fa, fb)
            total = sum(_dist(rail[j], rail[j + 1]) for j in range(len(rail) - 1))
            acc = sum(_dist(rail[j], rail[j + 1]) for j in range(seg))
            foot_factor = 0.0 if total <= 0 else (acc + seg_len * t) / total
            foot_factor = max(0.0, min(1.0, foot_factor))
            kind = 0
            param = float(foot_factor)
            cpidx = bases[track] + seg
            local_cp = seg
            dirflag = 0
            direction = _segment_direction(rail, seg)
            off = (p[0] - foot[0], p[1] - foot[1], p[2] - foot[2])
            counts["kind0"] += 1
            counts["section_hold"] = counts.get("section_hold", 0) + 1
        ok_a.data[i].value = 1
        track_a.data[i].value = int(track)
        kind_a.data[i].value = int(kind)
        param_a.data[i].value = float(param)
        cpidx_a.data[i].value = int(cpidx)
        dir_a.data[i].value = int(dirflag)
        off_a.data[i].vector = Vector(off)
        t0_a.data[i].vector = Vector(direction)
        p_a.data[i].vector = Vector(p)
        s0_a.data[i].vector = Vector(s0)
        station_a.data[i].value = int(si)
        points_a.data[i].value = int(n_points)
        cp_local_a.data[i].value = int(local_cp)
        rail_size_a.data[i].value = int(len(rail))
        rail_count_a.data[i].value = int(len(rails))
        reorder_a.data[i].value = 0
        counts["ok"] += 1
        counts["max_off"] = max(counts["max_off"],
                                math.sqrt(off[0] ** 2 + off[1] ** 2 + off[2] ** 2))
        counts["max_station_dist"] = max(counts["max_station_dist"], sd)
        counts["max_foot_dist"] = max(counts.get("max_foot_dist", 0.0), dist_rail)
        counts["tracks"][str(track)] = counts["tracks"].get(str(track), 0) + 1
    mesh.update()
    # R261: monotonic binding generation (shared with every object using this mesh).
    # Rows persist the generation they were checked against; a rebind bumps it.
    mesh[BIND_GEN_PROP] = int(mesh.get(BIND_GEN_PROP) or 0) + 1
    mesh["xlmt_bind_rev"] = REV_REORDER
    mesh["xlmt_bind_rail_count"] = int(len(rails))
    mesh["xlmt_bind_guide"] = guide.name
    mesh["_xl_rail_owner"] = guide
    mesh["xlmt_bind_has_owner"] = True
    mesh["xlmt_bind_points"] = int(n_points)
    mesh["xlmt_bind_ok_count"] = int(counts["ok"])
    mesh["xlmt_bind_source"] = source
    mesh["xlmt_bind_section_mode"] = section_mode
    mesh["xlmt_bind_off_mode"] = OFF_MODE[section_mode]
    # R240 structural snapshot: the control-point order at bind time.  Only the
    # reorder check reads it; the graph reads the per-point flag.
    bind_raw_digest, raw_animated = _bind_raw_marker(guide, runtime)
    snap = _snap_payload(raw_rails, REORDER_TOL,
                         rails_source if runtime["dynamic"] else None, bind_raw_digest, raw_animated)
    mesh[RAILS_PROP] = json.dumps(snap, separators=(",", ":"))
    # R253: keep every guide's baseline; the active one is also the legacy RAILS_PROP.
    _store_guide_snapshot(mesh, guide.name, raw_rails, REORDER_TOL,
                          rails_source if runtime["dynamic"] else None, bind_raw_digest, raw_animated)
    if runtime["dynamic"]:
        # R255: only a driven guide carries these, so every static binding keeps the
        # R240-R254 property set (payload digests of the old fixture stay identical).
        mesh["xlmt_bind_rails_source"] = rails_source
        mesh["xlmt_bind_eval_frame"] = int(bpy.context.scene.frame_current)
        mesh["xlmt_bind_eval_status"] = str((eval_info or {}).get("status") or "not_read")
    mesh["xlmt_bind_reorder_tracks"] = ""
    # R242 SPACE92: the stored payload is owner-local, matching Object Info RELATIVE.
    # The reorder snapshot below stays guide-local on purpose (see check_reorder).
    mesh["xlmt_bind_space"] = "host_local"
    rep.update({"status": "bound" if counts["ok"] else "nothing_bound",
                "points": n_points, "tracks": len(rails),
                "ok": counts["ok"], "kind0": counts["kind0"],
                "kind1": counts["kind1"],
                "unsupported": counts["unsupported"],
                "per_track": counts["tracks"],
                "max_offset_m": counts["max_off"],
                "max_station_distance_m": counts["max_station_dist"],
                "max_foot_distance_m": counts["max_foot_dist"],
                "on_rail_snap_points": counts.get("on_rail_snap", 0),
                "section_points": counts["ok"] - counts.get("on_rail_snap", 0),
                "section_hold_points": counts.get("section_hold", 0),
                "off_mode": OFF_MODE[section_mode],
                "station_counts": [len(c) for c in chains],
                "control_point_counts": [len(c) for c in cps],
                "mesh": mesh.name,
                "attrs": [{"name": a.name, "data_type": a.data_type,
                           "domain": a.domain, "len": len(a.data)}
                          for a in mesh.attributes if a.name in dict(ATTRS)]})
    if single_follow is not None and rep["status"] == "bound":
        rep["single_follow_requested"] = bool(single_follow)
        rep["single_follow_written"] = bool(set_single_follow(modifier, single_follow))
        rep["single_follow_now"] = get_single_follow(modifier)
    if rep["status"] == "bound":
        # R256: the fit inputs that the follow branch does not use.  Recorded on the
        # object so an explicit check can point at a change made after binding.
        fit_row = record_fit_bind(obj, modifier if fit_node is None else fit_node, guide, source)
        rep["fit_bind"] = {"recorded": bool(fit_row.get("recorded")),
                           "branch": fit_row["row"].get("branch")}
    return rep


def binding_state(obj):
    """Read back the persisted binding; safe on objects with no binding."""
    out = {"schema": "xl-c4d-dsh-r235-bind-state-v1",
           "object": getattr(obj, "name", None), "bound": False}
    if obj is None or obj.type != "MESH" or obj.data is None:
        out["status"] = "unsupported_object"
        return out
    mesh = obj.data
    integrity, missing = binding_integrity(mesh)
    out["binding_integrity"] = integrity
    out["invalid_attrs"] = list(missing)
    attrs = {}
    for name, dtype in ATTRS:
        attr = mesh.attributes.get(name)
        if attr is None:
            attrs[name] = {"present": False}
            continue
        row = {"present": True, "data_type": attr.data_type,
               "domain": attr.domain, "len": len(attr.data)}
        if name in missing:
            attrs[name] = dict(row, invalid=True)
            continue
        n = len(attr.data)
        if attr.data_type == "INT":
            row["values"] = [int(attr.data[i].value) for i in range(n)]
        elif attr.data_type == "FLOAT":
            row["values"] = [float(attr.data[i].value) for i in range(n)]
        else:
            row["values"] = [[float(attr.data[i].vector[j]) for j in range(3)]
                             for i in range(n)]
        attrs[name] = row
    out["attrs"] = attrs
    out["props"] = {k: mesh[k] for k in ("xlmt_bind_rev", "xlmt_bind_guide",
                                         "xlmt_bind_points", "xlmt_bind_ok_count",
                                         "xlmt_bind_source", "xlmt_bind_off_mode",
                                         "xlmt_bind_section_mode", "xlmt_bind_space",
                                         "xlmt_bind_rails_source",
                                         "xlmt_bind_eval_frame",
                                         "xlmt_bind_eval_status")
                    if k in mesh}
    out["bound"] = bool(attrs.get(OK_ATTR, {}).get("present")
                        and out["props"].get("xlmt_bind_rev") in REV_ACCEPTED)
    out["point_count_ok"] = bool(attrs.get(OK_ATTR, {}).get("present")
                                 and attrs[OK_ATTR].get("len") == len(mesh.vertices))
    out["stored_points"] = out["props"].get("xlmt_bind_points")
    out["stale_count"] = bool(out["bound"]
                              and (not out["point_count_ok"]
                                   or out["stored_points"] != len(mesh.vertices)))
    pa = attrs.get(POINTS_ATTR, {})
    pa_values = pa.get("values") or []
    out["points_attr"] = {
        "present": bool(pa.get("present")),
        "len": pa.get("len"),
        "distinct": sorted(set(int(v) for v in pa_values))[:8],
        "equals_stored_points": bool(pa.get("present")
                                     and out["stored_points"] is not None
                                     and all(int(v) == int(out["stored_points"])
                                             for v in pa_values)),
    }
    local_summary = {}
    for name in (CP_LOCAL_ATTR, RAIL_SIZE_ATTR, RAIL_COUNT_ATTR):
        row = attrs.get(name, {})
        vals = row.get("values") or []
        local_summary[name] = {
            "present": bool(row.get("present")),
            "len": row.get("len"),
            "distinct": sorted(set(int(v) for v in vals))[:8],
        }
    out["local_attrs"] = local_summary
    reorder = attrs.get(REORDER_ATTR, {})
    reorder_values = reorder.get("values") or []
    out["reorder"] = {
        "present": bool(reorder.get("present")),
        "count": sum(1 for v in reorder_values if int(v) > 0),
        "tracks": str(mesh.get("xlmt_bind_reorder_tracks") or ""),
    }
    out["rails_snapshot"] = {
        "present": bool(mesh.get(RAILS_PROP)),
        "tracks": None,
    }
    if mesh.get(RAILS_PROP):
        try:
            snap = json.loads(mesh[RAILS_PROP])
            out["rails_snapshot"]["tracks"] = [len(r) for r in snap.get("rails", [])]
            out["rails_snapshot"]["tol"] = snap.get("tol")
        except (TypeError, ValueError):
            out["rails_snapshot"]["present"] = False
    out["bound_guide"] = mesh.get("xlmt_bind_guide")
    out["snaps"] = {"present": bool(mesh.get(SNAPS_PROP)), "guides": {}}
    for name, snap in _read_snaps(mesh).items():
        try:
            out["snaps"]["guides"][str(name)] = {
                "space": snap.get("space"), "tol": snap.get("tol"),
                "tracks": [len(r) for r in (snap.get("rails") or [])]}
        except AttributeError:
            out["snaps"]["guides"][str(name)] = {"invalid": True}
    out["section_mode"] = (out["props"].get("xlmt_bind_section_mode")
                           or ("hold" if str(out["props"].get("xlmt_bind_off_mode", ""))
                               .startswith("hold") else "snap"))
    if integrity == "incomplete":
        out["status"] = "incomplete"
        out["bound"] = False
    elif not out["bound"]:
        out["status"] = "unbound"
    elif out["stale_count"]:
        out["status"] = "stale_count"
    elif out["reorder"]["count"] > 0:
        out["status"] = "reordered"
    else:
        out["status"] = "bound"
    out["guide_target"] = None
    return out


def state_digest(state):
    """Stable digest of the binding values, for before/after edit comparison."""
    import hashlib
    import json
    props = dict(state.get("props") or {})
    # the write source is provenance, not binding geometry
    props.pop("xlmt_bind_source", None)
    payload = {"attrs": {k: v.get("values") for k, v in state.get("attrs", {}).items()
                         if v.get("present")},
               "props": props}
    return hashlib.sha256(json.dumps(payload, sort_keys=True,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()

# ================================================================== R240 reorder gate
def _point_distance(a, b):
    return math.sqrt((float(a[0]) - float(b[0])) ** 2
                     + (float(a[1]) - float(b[1])) ** 2
                     + (float(a[2]) - float(b[2])) ** 2)


def _plain(value):
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if hasattr(value, "to_list"):
        return [_plain(v) for v in value.to_list()]
    return value


def _full_rail_match(old, cur, tol):
    from collections import Counter, deque
    if len(old) != len(cur) or not (math.isfinite(tol) and tol >= 0):
        return False
    if tol == 0:
        return Counter(map(tuple, old)) == Counter(map(tuple, cur))
    # Use 2*tol buckets with a one-bucket halo. At most linear storage.
    # Very high coordinates can overflow division for subnormal tolerances.
    width = 2.0 * tol
    def bucket(p):
        return tuple(math.floor(float(c) / width) for c in p)
    cells = {}
    try:
        for index, p in enumerate(old):
            cells.setdefault(bucket(p), []).append(index)
        keys = [bucket(p) for p in cur]
    except (OverflowError, ValueError):
        keys = None
    def neighbors(i):
        if keys is None:
            yield from range(len(old))
            return
        x, y, z = keys[i]
        for a in (x, x-1, x+1):
            for b in (y, y-1, y+1):
                for c in (z, z-1, z+1):
                    yield from cells.get((a,b,c), ())
    # Start with like-index pairs. A later point can displace an earlier
    # assignment if an augmenting path ends at a free original index.
    owner = [-1] * len(old)
    assigned = [-1] * len(cur)
    for i, (p, q) in enumerate(zip(old, cur)):
        if _point_distance(p, q) <= tol:
            owner[i] = assigned[i] = i
    for root in range(len(cur)):
        if assigned[root] >= 0:
            continue
        queue = deque([root])
        pred = {}
        seen = {root}
        free = None
        while queue and free is None:
            i = queue.popleft()
            for j in neighbors(i):
                if j in pred or not (_point_distance(cur[i], old[j]) <= tol):
                    continue
                pred[j] = i
                if owner[j] < 0:
                    free = j
                    break
                if owner[j] not in seen:
                    seen.add(owner[j])
                    queue.append(owner[j])
        if free is None:
            return False
        while free >= 0:
            i = pred[free]
            previous = assigned[i]
            assigned[i] = free
            owner[free] = i
            free = previous
    return True

def moved_rails(stored, rails, tol):
    import math, bisect
    if not stored or not rails or len(stored) != len(rails):
        return []
    try:
        if not math.isfinite(tol) or tol < 0:
            return []
        t = float(tol)
        bound = math.nextafter(t, math.inf)
    except (TypeError, ValueError, OverflowError):
        return []

    def clean(rail):
        out = []
        if not rail:
            return None
        for p in rail:
            try:
                if len(p) != 3:
                    return None
                a, b, c = p
                if not (math.isfinite(a) and math.isfinite(b) and math.isfinite(c)):
                    return None
            except (TypeError, ValueError, OverflowError):
                return None
            out.append((a, b, c))
        return out

    n = len(rails)
    old = [clean(r) for r in stored]
    cur = [clean(r) for r in rails]
    if None in old or None in cur:
        return []

    groups = {}
    for i, r in enumerate(old):
        groups.setdefault(len(r), []).append(i)
    need = {}
    for r in cur:
        need[len(r)] = need.get(len(r), 0) + 1
    if len(need) != len(groups):
        return []
    for L, ids in groups.items():
        if need.get(L) != len(ids):
            return []

    F = [r[0] for r in old]
    Z = [r[-1] for r in old]
    P = (F, Z)
    sel = ((0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2))
    idx = {}
    for L, ids in groups.items():
        ks = []
        for e, k in sel:
            s = sorted(ids, key=lambda i: P[e][i][k])
            ks.append((s, [P[e][i][k] for i in s], {i: j for j, i in enumerate(s)}))
        idx[L] = ks

    perm = []
    for r in cur:
        ks = idx[len(r)]
        p, q = r[0], r[-1]
        vals = (p[0], p[1], p[2], q[0], q[1], q[2])
        rng = []
        best = 0
        for k in range(6):
            xs = ks[k][1]
            lo = bisect.bisect_left(xs, math.nextafter(vals[k] - bound, -math.inf))
            hi = bisect.bisect_right(xs, math.nextafter(vals[k] + bound, math.inf))
            rng.append((lo, hi))
            if k == 0 or hi - lo < rng[best][1] - rng[best][0]:
                best = k
        hits = []
        s = ks[best][0]
        for pos in range(rng[best][0], rng[best][1]):
            i = s[pos]
            ok = True
            for k in range(6):
                if k != best:
                    lo, hi = rng[k]
                    if not (lo <= ks[k][2][i] < hi):
                        ok = False
                        break
            if not ok:
                continue
            o = old[i]
            if math.dist(p, o[0]) <= t and math.dist(q, o[-1]) <= t and all(
                    math.dist(x, y) <= t for x, y in zip(r, o)):
                hits.append(i)
                if len(hits) > 1:
                    break
        if len(hits) != 1:
            return []
        perm.append(hits[0])

    if len(set(perm)) != n:
        return []
    return [i for i in range(n) if perm[i] != i]


def _rail_order_check(stored, rails, tol):
    reordered, counted, unmatched = [], [], []
    for track, (cur, old) in enumerate(zip(rails, stored)):
        if len(cur) != len(old):
            counted.append(track)
        elif all(_point_distance(p, q) <= tol for p, q in zip(cur, old)):
            continue
        elif _full_rail_match(old, cur, tol):
            reordered.append(track)
        else:
            unmatched.append(track)
    # Distinguish an unambiguous complete exchange from a deformed rail.
    # Preserve point-count protection independently of the reorder warning.
    if (unmatched or counted) and len(stored) == len(rails) and len(stored) > 1:
        moved = moved_rails(stored, rails, tol)
        if moved:
            reordered = moved
            unmatched = []
    return reordered, counted, unmatched


def _shared_mesh_live(obj):
    """Every (object, live XL modifier) pair that evaluates obj.data.

    One mesh owns one binding snapshot and one per-point flag attribute.  A mesh can
    be evaluated by several live modifiers on one object, or by objects that share the
    same mesh data-block.  R240 checked only the first live modifier; R244 aggregates
    all of them against that single snapshot, which keeps the written flag identical
    no matter which object's panel runs the check.
    """
    from .modifier_library import live_spline_modifiers
    pairs = []
    seen = set()
    for owner in bpy.data.objects:
        if owner.type != "MESH" or owner.data is not obj.data:
            continue
        for modifier in live_spline_modifiers(owner):
            key = (owner.name, modifier.name)
            if key in seen:
                continue
            seen.add(key)
            pairs.append((owner, modifier))
    return pairs


def _bound_guide_name(mesh):
    if mesh.get("xlmt_bind_has_owner"):
        return getattr(mesh.get("_xl_rail_owner"), "name", "[导轨已移除]")
    return str(mesh.get("xlmt_bind_guide") or "")


def _snapshot_for_guide(mesh, guide_name, legacy):
    """The baseline that belongs to guide_name; legacy RAILS_PROP as fallback."""
    if mesh.get("xlmt_bind_has_owner"):
        guide_name = str(mesh.get("xlmt_bind_guide") or "")
    if guide_name:
        entry = _read_snaps(mesh).get(guide_name)
        if isinstance(entry, dict) and entry.get("rails"):
            return entry
    return legacy


def compare_evaluated_rails(stored, rails, tol=REORDER_TOL):
    """R260 pure comparison of one evaluated rail set against the bind snapshot.

    Same semantics as the R240/R255 order gate: a same-multiset permutation is
    *reordered*; a changed point count is *size_changed* (LOCAL89) and a changed rail
    count is *rail_count_changed* (RAILS90).  A plain point edit changes the multiset and
    therefore returns ordered, exactly like check_reorder().

    R269 adds two fields without changing the status table:
    "unmatched_tracks" lists the equal-length tracks whose points could not all be
    paired with the stored snapshot within the tolerance, and "geometry_matched" is
    False for such a result.  A driver that changes shape (in particular a whole-guide
    translation, which moves every point) used to collapse into "ordered" and the panel
    still printed the snapshot-consistent sentence; that sentence is only true when
    every point was paired.  The status stays "ordered" because ordered is the
    point-order verdict (a midpoint Z edit stays ordered, only an exchange is
    reordered).  No bpy access, so the offline unit test can exercise every branch.

    R270 (MAIN-DSH-373): the early outcomes are incomplete pairings too, not a matched
    geometry.  With no stored snapshot there is nothing to pair; an empty evaluated rail
    set, a changed rail count, and a changed per-track point count all leave evaluated
    points without a partner.  "geometry_matched" is therefore False in all four cases,
    while the status table stays exactly as before (no_snapshot / empty_geometry /
    rail_count_changed / size_changed).  A full reorder still pairs every point and stays
    True, so the R240/R255 point-order contract is untouched and old rows without the
    field keep their existing meaning.
    """
    stored = [list(rail) for rail in (stored or []) if rail]
    rails = [list(rail) for rail in (rails or []) if rail]
    out = {"status": None, "reordered_tracks": [], "size_changed_tracks": [],
           "unmatched_tracks": [], "geometry_matched": True,
           "stored_tracks": [len(rail) for rail in stored],
           "current_tracks": [len(rail) for rail in rails],
           "stored_points": sum(len(rail) for rail in stored),
           "current_points": sum(len(rail) for rail in rails)}
    if not stored:
        out["status"] = "no_snapshot"
        out["geometry_matched"] = False
        return out
    if not rails:
        out["status"] = "empty_geometry"
        out["geometry_matched"] = False
        return out
    if len(stored) != len(rails):
        out["status"] = "rail_count_changed"
        out["geometry_matched"] = False
        return out
    reordered, counted, unmatched = _rail_order_check(stored, rails, tol)
    out["reordered_tracks"] = reordered
    out["size_changed_tracks"] = counted
    out["unmatched_tracks"] = unmatched
    out["geometry_matched"] = not unmatched and not counted
    if reordered:
        out["status"] = "reordered"
    elif counted:
        out["status"] = "size_changed"
    else:
        out["status"] = "ordered"
    return out


def prune_fit_eval_rows(rows, live_names):
    """R261: drop persisted rows whose modifier no longer exists (rename/delete)."""
    if not isinstance(rows, dict):
        return {}
    keep = {str(name) for name in (live_names or ()) if name}
    return {str(key): value for key, value in rows.items() if str(key) in keep}


def fit_eval_row_state(row, mesh, guide_name, frame=None, guide_dynamic=None,
                       raw_digest=None, digest_unreadable=False, shape_mix=None):
    """R266/R267: how a persisted evaluated-check row relates to the current binding.

    "current"        same binding generation, the same guide, the same *kind* of guide
                       geometry as when the check ran (raw control points for a static
                       guide, evaluated geometry for a driven one) and - for a dynamic
                       guide - the same frame, and the guide's raw control points are the
                       ones the check saw.
    "guide_runtime_changed"
                       the guide stopped or started being driven since the check.  The
                       stored row records either the raw control points or the evaluated
                       geometry (row["source"]), so its result describes a different
                       input than the graph consumes now; a same-frame row must not be
                       shown as current in either direction.
    "prior_frame"    a dynamic row was checked on another frame.  The evaluated guide
                       can differ with the frame, so this row is not a current result.
    "guide_edited"   the guide's raw control points changed after the check.
    "guide_unreadable"
                       the row recorded a raw digest but the guide's control points can
                       no longer be read (spline type changed away from POLY, a rail lost
                       its points).  A fresh check refuses such a guide, so the stored
                       result cannot be reported as current.
    "stale_binding"  the row belongs to another binding generation or another guide,
                       or it is unreadable / has no generation.

    bpy-free: the caller passes the scene frame, whether the guide is driven, the digest
    of its raw control points and whether that digest exists at all, all read without a
    depsgraph.  current means "the check that was actually run still describes this
    binding identity"; it never promises that a parameter change only a depsgraph could
    see did not happen, and the panel says so and keeps the explicit re-check button.
    R267 precedence: binding identity > guide runtime kind > frame > unreadable digest >
    digest value.  A legacy row without a raw digest keeps the R266 behaviour and is not
    guessed either way.
    """
    if not isinstance(row, dict) or mesh is None:
        return "stale_binding"
    if not guide_name or str(row.get("guide") or "") != str(guide_name):
        return "stale_binding"
    try:
        if int(row.get("bind_gen")) != int(mesh.get(BIND_GEN_PROP) or 0):
            return "stale_binding"
    except (TypeError, ValueError):
        return "stale_binding"
    # R278: a row checked before the mesh was split/joined describes another vertex set.
    # Old rows wrote no mesh_vertices and keep the R266 behaviour (never guessed).
    if row.get("mesh_vertices") is not None:
        try:
            if int(row.get("mesh_vertices")) != len(mesh.vertices):
                return "stale_binding"
        except (TypeError, ValueError):
            return "stale_binding"
    row_dynamic = bool(row.get("dynamic"))
    if guide_dynamic is not None and row_dynamic != bool(guide_dynamic):
        return "guide_runtime_changed"
    if (row_dynamic or bool(guide_dynamic)) and frame is not None:
        try:
            if int(row.get("frame") or 0) != int(frame):
                return "prior_frame"
        except (TypeError, ValueError):
            return "prior_frame"
    if digest_unreadable and row.get("raw_digest"):
        return "guide_unreadable"
    if (raw_digest and row.get("raw_digest")
            and str(row.get("raw_digest")) != str(raw_digest)):
        return "guide_edited"
    if shape_mix is not None and str(row.get("shape_mix") or "") != shape_mix:
        return "shape_edited"
    return "current"


def fit_eval_display_severity(row, state):
    """R273: merged display policy for one persisted evaluated-check row.

    The R269/R270 candidate turns every unpaired row into an ERROR; the R266/R267
    six-state contract calls a freshly checked driven frame "current" and draws it as
    INFO.  Both can hold: row *currency* and pairing *completeness* are two channels.
    This helper decides only the icon; the row text still says the evaluated geometry
    differs from the bind snapshot whenever the points could not be paired.

    ERROR is reserved for rows whose verdict must not be used as a current result:
      * any non-current state (prior_frame / guide_edited / guide_runtime_changed /
        guide_unreadable / stale_binding);
      * any status other than ordered / foreign_guide (reordered, size_changed,
        rail_count_changed, no_snapshot, empty_geometry, evaluated_unavailable, ...);
      * ordered but unpaired on a static control-point check: the raw guide differs from
        the bind snapshot, so the binding needs a re-check or a rebind.
    A driven evaluated-geometry row that is current and ordered keeps INFO: the driver
    moves the evaluated guide every frame, the difference is expected, and the operator
    ran the check on exactly that frame.  The text carries the caveat, so nothing claims
    the evaluated geometry equals the snapshot.

    bpy-free: only already-stored row fields plus the fit_eval_row_state() result.
    """
    if state != "current":
        return "ERROR"
    if not isinstance(row, dict):
        return "ERROR"
    status = str(row.get("status") or "")
    if status == "foreign_guide":
        return "INFO"
    if status != "ordered":
        return "ERROR"
    if row.get("bind_raw_state") in ("changed", "unreadable"):
        return "ERROR"
    if bool(row.get("geometry_matched", True)):
        return "INFO"
    if bool(row.get("dynamic")) and str(row.get("source") or "") == "evaluated_geometry":
        return "INFO"
    return "ERROR"


def fit_eval_row_current(row, mesh, guide_name, frame=None, guide_dynamic=None,
                         raw_digest=None, digest_unreadable=False, shape_mix=None):
    """R261: a persisted row still describes this binding and this modifier's guide.

    bind_object() bumps BIND_GEN_PROP on every successful bind/rebind, and the property
    lives on the mesh, so a rebind invalidates the rows of *every* object that shares
    that mesh even when the guide name and the modifier stack did not change.  The guide
    comparison catches a modifier retargeted to another guide without any rebind.
    A row written before R261 has no bind_gen and is reported stale, never guessed.
    R266 narrows it to fit_eval_row_state() == "current" (frame + raw guide digest).
    """
    return fit_eval_row_state(row, mesh, guide_name, frame=frame,
                              guide_dynamic=guide_dynamic,
                              raw_digest=raw_digest,
                              digest_unreadable=digest_unreadable, shape_mix=shape_mix) == "current"


def fit_eval_check(obj, modifier=None, depsgraph=None, tol=REORDER_TOL):
    """R260 per-modifier explicit evaluated check (operator only, never a draw).

    The multi-live gap left by R255: one mesh owns one binding, but every live XL
    modifier has its own guide input.  For the modifier that points at the mesh's bound
    guide this reads the *evaluated* GeometrySet the graph consumes (guide_evaluated())
    and compares it with that guide's bind-time snapshot.  A modifier pointing at any
    other guide is reported as foreign_guide without evaluating it or judging it against
    the bound payload, so two live modifiers cannot silently borrow each other's rails.

    This function only reads geometry and writes nothing.  The operator stores the result
    on the object; the panel displays that stored row.  A depsgraph evaluation here is
    legal only because the caller is the explicit operator (R255 contract).
    """
    from .modifier_library import live_spline_modifiers

    out = {"schema": FIT_EVAL_SCHEMA, "object": getattr(obj, "name", None),
           "modifier": getattr(modifier, "name", None), "status": None,
           "evaluated": False, "foreign": False, "source": None,
           "guide": None, "bound_guide": None, "eval_status": None,
           "dynamic": False, "tracks": [], "points": 0, "curve_type": None,
           "stored_tracks": [], "stored_points": 0, "reordered_tracks": [],
           "size_changed_tracks": [], "first_point": None, "z_min": None,
           "z_max": None, "frame": int(getattr(bpy.context.scene, "frame_current", 0) or 0)}
    if obj is None or obj.type != "MESH" or obj.data is None:
        out["status"] = "unsupported_object"
        return out
    mesh = obj.data
    out["rev"] = mesh.get("xlmt_bind_rev")
    out["bind_gen"] = int(mesh.get(BIND_GEN_PROP) or 0)
    out["mesh_vertices"] = len(mesh.vertices)
    live = live_spline_modifiers(obj)
    out["live_modifiers"] = [m.name for m in live]
    if modifier is None:
        modifier = live[0] if len(live) == 1 else None
    if modifier is None:
        out["status"] = "no_modifier"
        return out
    out["modifier"] = modifier.name
    if mesh.get("xlmt_bind_rev") not in REV_ACCEPTED or not binding_present(mesh):
        out["status"] = "not_bound"
        return out
    guide = guide_from_modifier(modifier)
    if guide is None:
        out["status"] = "no_guide"
        return out
    out["guide"] = guide.name
    bound_guide = _bound_guide_name(mesh)
    out["bound_guide"] = bound_guide or None
    if bound_guide and not _bound_guide_matches(mesh, guide):
        out["status"] = "foreign_guide"
        out["foreign"] = True
        out["note"] = ("外来 guide：本网格绑定属于 %s；不求值、不判定" % bound_guide)
        return out
    legacy = {}
    raw = mesh.get(RAILS_PROP)
    if raw:
        try:
            legacy = json.loads(raw) or {}
        except (TypeError, ValueError):
            legacy = {}
    snapshot = _snapshot_for_guide(mesh, bound_guide, legacy)
    stored = (snapshot or {}).get("rails") or []
    out["snapshot_source"] = (snapshot or {}).get("source") or "control_points"
    runtime = guide_runtime(guide)
    out["dynamic"] = bool(runtime.get("dynamic"))
    # R266: the digest of the raw control points the caller checked.  The panel
    # recomputes it from the same raw data, so an edit made after this check is visible
    # without ever evaluating a depsgraph in a draw.
    out["raw_digest"] = guide_raw_digest(guide)
    out["shape_mix"] = _shape_mix_signature(guide)
    if out["dynamic"] or "bind_raw_digest" in snapshot or snapshot.get("raw_animated"):
        out["bind_raw_state"] = _bind_raw_state(snapshot, runtime, out["raw_digest"])
    out["bind_raw_rebased"] = bool(snapshot.get("legacy_rebased"))
    if out["dynamic"]:
        info = guide_evaluated(guide, depsgraph)
        out["eval_status"] = info.get("status")
        out["source"] = info.get("source")
        out["evaluated"] = info.get("status") == "evaluated"
        out["curve_type"] = info.get("curve_type")
        rails = info.get("rails")
        if rails is None:
            out["status"] = "evaluated_unavailable"
            return out
        out["tracks"] = list(info.get("tracks") or [])
        out["points"] = int(info.get("points") or 0)
    else:
        rails = guide_rails(guide)
        out["source"] = "control_points"
        if rails is None:
            out["status"] = "unsupported_guide"
            return out
        out["tracks"] = [len(rail) for rail in rails]
        out["points"] = sum(len(rail) for rail in rails)
    flat = [point for rail in rails for point in rail]
    if flat:
        out["first_point"] = [float(v) for v in flat[0]]
        out["z_min"] = min(float(point[2]) for point in flat)
        out["z_max"] = max(float(point[2]) for point in flat)
    out.update(compare_evaluated_rails(stored, rails, tol))
    return out


def _clear_reorder_flags(mesh):
    """Zero the per-point flag and drop the stale reorder label (rail-count fallback)."""
    out = {"flags_cleared": False, "label_cleared": False, "changed": False}
    attr = mesh.attributes.get(REORDER_ATTR)
    if (attr is not None and attr.data_type == "INT"
            and len(attr.data) == len(mesh.vertices)):
        if any(int(attr.data[i].value) > 0 for i in range(len(attr.data))):
            for i in range(len(attr.data)):
                attr.data[i].value = 0
            out["flags_cleared"] = True
            out["changed"] = True
    if mesh.get("xlmt_bind_reorder_tracks"):
        mesh["xlmt_bind_reorder_tracks"] = ""
        out["label_cleared"] = True
        out["changed"] = True
    return out


def reorder_guard(mesh, rep):
    status, invalid = binding_integrity(mesh)
    if status not in ("incomplete", "stale_count"):
        return False
    rep["status"] = status
    rep["invalid_attributes"] = list(invalid)
    rep["changed"] = False
    if status == "stale_count":
        rep["reason"] = "绑定点数已变化，重新绑定后再刷新轨道顺序。"
    else:
        names = "、".join(invalid) if invalid else "未知属性"
        rep["reason"] = "绑定属性不完整（%s），请重新绑定后再刷新轨道顺序。" % names
    return True


def preview_flags(rep, union_reordered, count_changed, tracks_attr):
    if count_changed:
        rep["precedence"] = "rail_count"
        rep["reordered_suppressed"] = sorted(union_reordered)
        rep["status"] = "rail_count_changed"
        rep["flags_cleared"] = False
        rep["label_cleared"] = False
        rep["flagged_points"] = 0
        rep["preview_label"] = ""
        rep["changed"] = False
        return rep
    rep["precedence"] = ("reorder" if union_reordered
                         else ("rail_size" if rep.get("size_changed_tracks")
                               else "none"))
    flagged = 0
    if tracks_attr is not None:
        for i in range(len(tracks_attr.data)):
            if int(tracks_attr.data[i].value) in union_reordered:
                flagged += 1
    rep["flagged_points"] = flagged
    rep["preview_label"] = ",".join(str(t) for t in sorted(union_reordered))
    rep["changed"] = False
    rep["status"] = "reordered" if union_reordered else "ordered"
    return rep


def check_reorder(obj, tol=REORDER_TOL, evaluated=False, *, preview=False):
    """Compare the mesh's *bound* guide with that guide's own bind-time snapshot.

    R240 semantics per guide: a rail is flagged only when its current point multiset
    equals the bind-time multiset (within tol) *and* the sequence differs.  A normal
    point edit changes the multiset, so following stays enabled; a permutation
    (swap/reverse) keeps it and is flagged.

    R253 ownership: a mesh owns one active binding (xlmt_bind_guide) and one snapshot
    per guide (xlmt_bind_snaps).  Only live modifiers whose guide is the bound guide
    take part in the union; a live modifier pointing at any other guide is reported as
    "foreign_guide" and can neither write flags nor trigger the rail-count suppression.
    That keeps the flag meaningful for the binding that is actually persisted, and a
    rebind to another guide no longer loses the first guide's baseline.

    Explicit precedence for the bound guide: whole-rail count change (RAILS90) >
    per-rail point-count change (LOCAL89) > same-count order permutation > normal
    follow.  On a whole-rail count change the graph disables FOLLOW for the whole
    mesh, so this function now explicitly clears the per-point flags and the
    xlmt_bind_reorder_tracks label instead of leaving them stale (R253 (c)).

    R255: evaluated=True is only for the explicit operator.  It reads the driven guide
    through guide_evaluated() (the GeometrySet the graph consumes) and compares that;
    the default path is the R254 disclosure because panel draw and the depsgraph
    update handler must never evaluate a depsgraph in place.
    """
    rep = {"schema": "xl-c4d-dsh-r255-reorder-check-v1",
           "object": getattr(obj, "name", None), "changed": False,
           "reordered_tracks": [], "flagged_points": 0, "per_modifier": [],
           "foreign_modifiers": 0, "bound_modifiers": 0, "precedence": "none",
           "evaluated": bool(evaluated)}
    if obj is None or obj.type != "MESH" or obj.data is None:
        rep["status"] = "unsupported_object"
        return rep
    mesh = obj.data
    rep["rev"] = mesh.get("xlmt_bind_rev")
    if rep["rev"] not in REV_ACCEPTED:
        rep["status"] = "not_bound"
        return rep
    if reorder_guard(mesh, rep):
        return rep
    raw = mesh.get(RAILS_PROP)
    snaps = _read_snaps(mesh)
    if not raw and not snaps:
        rep["status"] = "no_snapshot"
        return rep
    legacy = {}
    if raw:
        try:
            legacy = json.loads(raw)
        except (TypeError, ValueError):
            rep["status"] = "bad_snapshot"
            return rep
    bound_guide = _bound_guide_name(mesh)
    rep["bound_guide"] = bound_guide or None
    snapshot = _snapshot_for_guide(mesh, bound_guide, legacy)
    stored = snapshot.get("rails") or []
    if not stored:
        rep["status"] = "no_snapshot"
        return rep
    rep["stored_tracks"] = len(stored)
    rep["stored_rails_source"] = snapshot.get("source") or "control_points"
    pairs = _shared_mesh_live(obj)
    rep["live_modifiers"] = len(pairs)
    rep["mesh"] = mesh.name
    rep["objects"] = sorted({owner.name for owner, _m in pairs})
    if not pairs:
        rep["status"] = "no_modifier"
        return rep
    tracks_attr = mesh.attributes.get(TRACK_ATTR)
    if tracks_attr is None or len(tracks_attr.data) != len(mesh.vertices):
        rep["status"] = "no_track_attr"
        return rep
    union_reordered, union_size = set(), set()
    count_changed = False
    own_modifiers = 0
    for owner, modifier in pairs:
        row = {"object": owner.name, "modifier": modifier.name, "guide": None,
               "status": None, "stored_tracks": len(stored),
               "current_tracks": None, "reordered_tracks": [],
               "size_changed_tracks": [], "count_changed": False,
               "bound": False}
        guide = guide_from_modifier(modifier)
        if guide is None:
            row["status"] = "no_guide"
            rep["per_modifier"].append(row)
            continue
        row["guide"] = guide.name
        runtime = guide_runtime(guide)
        rails_source = "control_points"
        eval_status = None
        rails = None
        if runtime["dynamic"] and evaluated:
            # R255: only an explicit operator call may evaluate; panel draw and the
            # depsgraph update handler keep the R254 disclosure (no evaluation there).
            info = guide_evaluated(guide)
            eval_status = info.get("status")
            rails = info.get("rails")
            rep.setdefault("guide_evaluated", {})[guide.name] = {
                "status": eval_status, "tracks": info.get("tracks"),
                "points": info.get("points"), "curve_type": info.get("curve_type")}
            if rails is not None:
                rails_source = "evaluated_geometry"
        if rails is None:
            rails = guide_rails(guide)
        if rails is None:
            row["status"] = "unsupported_guide"
            rep["per_modifier"].append(row)
            continue
        row["current_tracks"] = len(rails)
        row["rails_source"] = rails_source
        row["eval_status"] = eval_status
        if bound_guide and not _bound_guide_matches(mesh, guide):
            # R253 (b): a foreign guide is only reported; it never joins the union,
            # never counts as a rail-count change and never rewrites the flags.
            row["status"] = "foreign_guide"
            rep["foreign_modifiers"] += 1
            rep["per_modifier"].append(row)
            continue
        row["bound"] = True
        own_modifiers += 1
        if runtime["dynamic"] and rails_source != "evaluated_geometry":
            # R254/R255: the graph evaluates the guide through Object Info.  Without an
            # explicit evaluated readback (panel draw, depsgraph handler) or when that
            # readback is not usable, disclose the state and write nothing.
            row["status"] = "guide_dynamic"
            row["guide_runtime"] = runtime
            row["stored_rails_source"] = snapshot.get("source") or "control_points"
            rep["guide_dynamic"] = runtime
            rep["per_modifier"].append(row)
            continue
        if len(stored) != len(rails):
            # RAILS90: a whole-rail add/remove invalidates every later track index;
            # the graph disables FOLLOW for the entire mesh.  R253 (c) clears the
            # order flag/label here because they can no longer describe the binding.
            row["status"] = "rail_count_changed"
            row["count_changed"] = True
            count_changed = True
            rep["per_modifier"].append(row)
            continue
        reordered, counted, unmatched = _rail_order_check(stored, rails, tol)
        row["unmatched_tracks"] = unmatched
        row["geometry_matched"] = not counted and not unmatched
        row["reordered_tracks"] = reordered
        row["size_changed_tracks"] = counted
        row["status"] = "reordered" if reordered else "ordered"
        union_reordered.update(reordered)
        union_size.update(counted)
        rep["per_modifier"].append(row)
    rep["bound_modifiers"] = own_modifiers
    rep["guide"] = bound_guide or (rep["per_modifier"][0]["guide"]
                                   if rep["per_modifier"] else None)
    rep["reordered_tracks"] = sorted(union_reordered)
    rep["size_changed_tracks"] = sorted(union_size)
    if rep.get("guide_dynamic"):
        # R254: never claim ordered/reordered for a driven guide; flags stay as saved.
        rep["status"] = "guide_dynamic"
        rep["precedence"] = "guide_dynamic"
        rep["current_tracks"] = (rep["per_modifier"][0].get("current_tracks")
                                  if rep["per_modifier"] else None)
        attr = mesh.attributes.get(REORDER_ATTR)
        if attr is not None and len(attr.data) == len(mesh.vertices):
            rep["flagged_points"] = sum(1 for i in range(len(attr.data))
                                        if int(attr.data[i].value) > 0)
        rep["changed"] = False
        return rep
    if bound_guide and not own_modifiers:
        # The bound guide's modifier is gone/disabled (e.g. the input was retargeted
        # without a rebind).  Report it and leave the flags alone: nothing can be
        # compared, so clearing them would silently change the evaluation.
        rep["status"] = "bound_guide_not_live"
        attr = mesh.attributes.get(REORDER_ATTR)
        if attr is not None and len(attr.data) == len(mesh.vertices):
            rep["flagged_points"] = sum(1 for i in range(len(attr.data))
                                        if int(attr.data[i].value) > 0)
        return rep
    bound_rows = [row for row in rep["per_modifier"] if row.get("bound")]
    rep["current_tracks"] = (bound_rows[0].get("current_tracks")
                             if bound_rows else None)
    if preview:
        return preview_flags(rep, union_reordered, count_changed, tracks_attr)
    if count_changed:
        rep["precedence"] = "rail_count"
        rep["reordered_suppressed"] = sorted(union_reordered)
        rep["status"] = "rail_count_changed"
        cleared = _clear_reorder_flags(mesh)
        rep["flags_cleared"] = cleared["flags_cleared"]
        rep["label_cleared"] = cleared["label_cleared"]
        rep["flagged_points"] = 0
        rep["changed"] = cleared["changed"]
        if cleared["changed"]:
            mesh.update()
            obj.update_tag()
        return rep
    rep["precedence"] = ("reorder" if union_reordered
                         else ("rail_size" if union_size else "none"))
    attr = mesh.attributes.get(REORDER_ATTR)
    if attr is None or attr.data_type != "INT" or len(attr.data) != len(mesh.vertices):
        attr = _ensure_attr(mesh, REORDER_ATTR, "INT")
    wanted = [1 if int(tracks_attr.data[i].value) in union_reordered else 0
              for i in range(len(mesh.vertices))]
    changed = False
    for i, value in enumerate(wanted):
        if int(attr.data[i].value) != value:
            attr.data[i].value = value
            changed = True
    new_label = ",".join(str(t) for t in sorted(union_reordered))
    if str(mesh.get("xlmt_bind_reorder_tracks") or "") != new_label:
        mesh["xlmt_bind_reorder_tracks"] = new_label
        changed = True
    rep["flagged_points"] = sum(wanted)
    rep["changed"] = changed
    rep["status"] = "reordered" if union_reordered else "ordered"
    if changed:
        mesh.update()
        obj.update_tag()
    return rep


def check_reorder_evaluated(obj, tol=REORDER_TOL):
    """Explicit operator entry: compare a driven guide's *evaluated* rails (R255)."""
    return check_reorder(obj, tol, evaluated=True)


def evaluated_report(obj):
    """Read the evaluated point count and persisted labels for the panel hint."""
    rep = {"schema": "xl-c4d-dsh-r240-evaluated-v1",
           "object": getattr(obj, "name", None)}
    if obj is None or obj.type != "MESH" or obj.data is None:
        rep["status"] = "unsupported_object"
        return rep
    mesh = obj.data
    rep["mesh_count"] = len(mesh.vertices)
    rep["stored_points"] = mesh.get("xlmt_bind_points")
    try:
        obj.update_tag()
        bpy.context.view_layer.update()
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()
        evaluated = obj.evaluated_get(dg)
        out = evaluated.to_mesh()
        try:
            count = len(out.vertices)
            ok_a = out.attributes.get(OK_ATTR)
            points_a = out.attributes.get(POINTS_ATTR)
            reorder_a = out.attributes.get(REORDER_ATTR)
            ok_count = 0
            for i in range(count):
                if ok_a is not None and int(ok_a.data[i].value) < 1:
                    continue
                if points_a is not None:
                    stored = int(points_a.data[i].value)
                    if stored not in (0, count):
                        continue
                if reorder_a is not None and int(reorder_a.data[i].value) > 0:
                    continue
                ok_count += 1
            rep.update({"status": "ok", "count": count, "gate_ok": ok_count,
                        "ok_attr": ok_a is not None,
                        "points_attr": points_a is not None,
                        "reorder_attr": reorder_a is not None})
        finally:
            evaluated.to_mesh_clear()
    except Exception as exc:  # noqa: BLE001 - panel hint must never break a draw
        rep["status"] = "error"
        rep["error"] = "%s: %s" % (type(exc).__name__, exc)
    return rep


def snapshot_binding(obj, modifier=None):
    """A JSON-safe copy of everything an explicit rebind changes."""
    state = binding_state(obj)
    mesh = obj.data
    snap = {
        "schema": "xl-c4d-dsh-r240-binding-snapshot-v1",
        "mesh_name": mesh.name,
        "points": len(mesh.vertices),
        "modifier": getattr(modifier, "name", None),
        "guide": getattr(guide_from_modifier(modifier), "name", None),
        "attrs": {name: {"present": bool(row.get("present")),
                         "data_type": row.get("data_type"),
                         "values": _plain(row.get("values"))}
                  for name, row in (state.get("attrs") or {}).items()},
        "mesh_props": {str(k): _plain(mesh[k]) for k in mesh.keys()
                       if str(k).startswith("xlmt_bind_")},
        "obj_props": {str(k): _plain(obj[k]) for k in obj.keys()
                      if str(k).startswith("xl_spline_")},
    }
    if mesh.get("xlmt_bind_has_owner"):
        snap["owner_guide"] = getattr(mesh.get("_xl_rail_owner"), "name", None)
    for name in state.get("invalid_attrs", ()):
        attr = mesh.attributes.get(name)
        if attr is None:
            continue
        if attr.domain not in ("POINT", "EDGE", "FACE", "CORNER") or attr.data_type not in ("INT","FLOAT","FLOAT_VECTOR"):
            snap["unsupported_backup"] = True
            continue
        snap["attrs"][name] = dict(
            present=True, data_type=attr.data_type, original_domain=attr.domain,
            values=([list(v.vector) for v in attr.data] if attr.data_type == "FLOAT_VECTOR"
                    else [v.value for v in attr.data]))
    return json.loads(json.dumps(snap))


def snapshot_digest(snap):
    """Stable short digest of the binding payload of a snapshot.

    Mesh name, point count and modifier name are deliberately excluded: a shared-mesh
    rebind copies the mesh (new name) and must still compare equal after undo.  The
    digest covers exactly what an explicit rebind writes: the POINT attributes, the
    xlmt_bind_* mesh properties and the xl_spline_* object properties.
    """
    import hashlib
    bookkeeping = ("xl_spline_undo_", "xl_spline_redo_")
    obj_props = {k: v for k, v in (snap.get("obj_props") or {}).items()
                 if not str(k).startswith(bookkeeping)}
    payload = {"attrs": snap.get("attrs"), "mesh_props": snap.get("mesh_props"),
               "obj_props": obj_props}
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def snapshot_shape_error(snap):
    """R324 structural preflight for snapshot_binding() data.

    Returns None when the snapshot is safe for restore_binding() to consume,
    otherwise a short English error code.  Only shape is inspected here; the
    per-row value count/type checks stay in the restore function.  Old-version
    and unbound snapshots (no property maps / no reorder revision) are left
    alone, and an explicit present=False row is valid for undoing a previously
    missing attribute.
    """
    if not isinstance(snap, dict):
        return "snapshot_not_dict"

    attrs = snap.get("attrs")
    if attrs is not None and not isinstance(attrs, dict):
        return "invalid_attributes"

    mesh_props = snap.get("mesh_props")
    if mesh_props is not None:
        if not isinstance(mesh_props, dict):
            return "invalid_mesh_props"
        for key in mesh_props:
            if not isinstance(key, str) or not key.startswith("xlmt_bind_"):
                return "invalid_mesh_prop_key"

    obj_props = snap.get("obj_props")
    if obj_props is not None:
        if not isinstance(obj_props, dict):
            return "invalid_obj_props"
        for key in obj_props:
            if not isinstance(key, str) or not key.startswith("xl_spline_"):
                return "invalid_obj_prop_key"

    # Only a complete, currently reordered binding must carry every ATTRS row;
    # otherwise a partial/legacy snapshot would make restore delete bindings.
    if isinstance(mesh_props, dict):
        rev = mesh_props.get("xlmt_bind_rev")
        if rev == REV_REORDER:
            if not isinstance(attrs, dict):
                return "missing_attributes"
            for name, _dtype in ATTRS:
                row = attrs.get(name)
                if not isinstance(row, dict):
                    return "missing_attribute_row"
                if not isinstance(row.get("present"), bool):
                    return "invalid_present_flag"

    return None


def restore_binding(obj, snap, *, restore_guide=True):
    """Restore a snapshot_binding() state (attributes, props, guide input).

    R241: a rebind on a shared mesh copies that mesh first (mesh.users > 1), so the mesh
    name legitimately changes.  The snapshot is still valid when the point count matches:
    restore it onto the current mesh and say so in the report instead of refusing with
    mesh_changed (the R240 behaviour that only covered single-user meshes).
    """
    rep = {"schema": "xl-c4d-dsh-r241-binding-restore-v1",
           "object": getattr(obj, "name", None)}
    shape_error = snapshot_shape_error(snap)
    if isinstance(snap,dict) and snap.get("unsupported_backup"):
        rep["status"] = "unsupported_backup"
        return rep
    if shape_error:
        rep["status"] = shape_error
        return rep
    if obj is None or obj.type != "MESH" or obj.data is None:
        rep["status"] = "unsupported_object"
        return rep
    mesh = obj.data
    if len(mesh.vertices) != snap.get("points"):
        rep["status"] = "mesh_changed"
        return rep
    rep["mesh_identity_changed"] = mesh.name != snap.get("mesh_name")
    rep["mesh_name"] = mesh.name
    # Validate all rows before removing a single existing attribute.
    import math
    expected = dict(ATTRS)
    attrs = snap.get("attrs") or {}
    if not isinstance(attrs, dict):
        rep["status"] = "invalid_attributes"
        return rep
    for name, row in attrs.items():
        if name not in expected or not isinstance(row, dict):
            rep["status"] = "invalid_attribute"
            return rep
        if not row.get("present"):
            continue
        values = row.get("values")
        dtype = row.get("data_type")
        domain = row.get("original_domain", "POINT")
        size = {"POINT":len(mesh.vertices),"EDGE":len(mesh.edges),
                "FACE":len(mesh.polygons),"CORNER":len(mesh.loops)}
        if not isinstance(domain, str) or domain not in size:
            rep["status"] = "invalid_attribute_domain"
            return rep
        if not isinstance(values, (list, tuple)) or len(values) != size[domain]:
            rep["status"] = "value_count_mismatch"
            return rep
        original = "original_domain" in row
        if dtype not in ("INT","FLOAT","FLOAT_VECTOR") or (not original and dtype != expected[name]):
            rep["status"] = "attribute_type_mismatch"
            return rep
        for value in values:
            if dtype == "INT":
                ok = type(value) is int and -2147483648 <= value <= 2147483647
            else:
                parts = value if dtype == "FLOAT_VECTOR" else (value,)
                ok = (isinstance(parts, (tuple, list))
                      and len(parts) == (3 if dtype == "FLOAT_VECTOR" else 1)
                      and all(type(x) in (float, int) and abs(x) <= 3.4028234663852886e38
                              and math.isfinite(x) for x in parts))
            if not ok:
                rep["status"] = "invalid_attribute_value"
                return rep
    # The original push records an explicit None for an empty socket. Older
    # snapshots without "guide" must not change the input. A named target
    # that disappeared is not interchangeable with a deliberately empty socket.
    restore_owner = None
    if (snap.get("mesh_props") or {}).get("xlmt_bind_has_owner"):
        owner_name = snap.get("owner_guide")
        restore_owner = bpy.data.objects.get(owner_name) if isinstance(owner_name, str) else None
        if restore_owner is None or restore_owner.type != "CURVE":
            rep["status"] = "missing_or_invalid_guide"
            return rep
    rep["guide_restored"] = False
    if restore_guide and snap.get("modifier") and "guide" in snap:
        modifier = obj.modifiers.get(snap["modifier"])
        if modifier is None or modifier.type != "NODES" or modifier.node_group is None:
            rep["status"] = "missing_modifier"
            return rep
        name = snap["guide"]
        if name is not None and (not isinstance(name, str) or not name):
            rep["status"] = "invalid_guide_name"
            return rep
        guide = bpy.data.objects.get(name) if name is not None else None
        if name is not None and (guide is None or guide.type != "CURVE"):
            rep["status"] = "missing_or_invalid_guide"
            return rep
        identifier = guide_identifier(modifier.node_group)
        if identifier is None:
            rep["status"] = "missing_guide_input"
            return rep
        from ..utils.modifier_inputs import get_modifier_input
        previous = get_modifier_input(modifier, identifier, None)
        try:
            if previous != guide:
                if not set_binding_guide(modifier, guide):
                    raise RuntimeError("guide input was not writable")
                if get_modifier_input(modifier, identifier, None) != guide:
                    raise RuntimeError("guide input did not persist")
        except (TypeError, AttributeError, KeyError, ValueError, RuntimeError, ReferenceError):
            rep["status"] = "guide_write_failed"
            try:
                if get_modifier_input(modifier, identifier, None) != previous:
                    set_binding_guide(modifier, previous)
                    if get_modifier_input(modifier, identifier, None) != previous:
                        rep["status"] = "guide_rollback_failed"
            except (TypeError, AttributeError, KeyError, ValueError, RuntimeError, ReferenceError):
                rep["status"] = "guide_rollback_failed"
            return rep
        rep["guide_restored"] = True
    _remove_attrs(mesh)
    written = 0
    for name, row in (snap.get("attrs") or {}).items():
        if not row.get("present"):
            continue
        dtype = row.get("data_type")
        values = row.get("values")
        attr = mesh.attributes.new(name=name,type=dtype,domain=row.get("original_domain","POINT"))
        for i, value in enumerate(values):
            if dtype == "INT":
                attr.data[i].value = int(value)
            elif dtype == "FLOAT":
                attr.data[i].value = float(value)
            else:
                attr.data[i].vector = Vector(value)
        written += 1
    for key in [k for k in mesh.keys() if str(k).startswith("xlmt_bind_")]:
        del mesh[key]
    if "_xl_rail_owner" in mesh:
        del mesh["_xl_rail_owner"]
    if restore_owner is not None:
        mesh["_xl_rail_owner"] = restore_owner
    for key, value in (snap.get("mesh_props") or {}).items():
        mesh[key] = value
    mesh.update()
    for key in [k for k in obj.keys() if str(k).startswith("xl_spline_")]:
        del obj[key]
    for key, value in (snap.get("obj_props") or {}).items():
        obj[key] = value
    rep["attrs_written"] = written
    rep["status"] = "restored"
    obj.update_tag()
    return rep


# ================================================================== R242 snapshot backfill
BACKFILL_PROP = "xlmt_bind_snapshot_backfilled"


def snapshot_status(obj):
    """Report whether a bound object carries the R240 reorder baseline."""
    rep = {"schema": "xl-c4d-dsh-r242-snapshot-v1",
           "object": getattr(obj, "name", None), "has_snapshot": False,
           "backfilled": False}
    if obj is None or obj.type != "MESH" or obj.data is None:
        rep["status"] = "unsupported_object"
        return rep
    mesh = obj.data
    rep["rev"] = mesh.get("xlmt_bind_rev")
    if rep["rev"] not in REV_ACCEPTED:
        rep["status"] = "not_bound"
        return rep
    rep["has_snapshot"] = bool(mesh.get(RAILS_PROP))
    rep["backfilled"] = bool(mesh.get(BACKFILL_PROP))
    rep["status"] = "present" if rep["has_snapshot"] else "missing"
    return rep


def backfill_snapshot(obj, tol=REORDER_TOL):
    """Optional baseline for a pre-R240 binding that has no xlmt_bind_rails snapshot.

    The snapshot is only written when the live guide still matches the stored structure
    (whole-guide rail count when known, and every used track's stored rail size), so a
    guide that already changed shape is never silently legitimised.  The binding payload
    (tracks, stations, offsets, tangents) is not touched; its digest must stay identical.
    """
    rep = {"schema": "xl-c4d-dsh-r242-backfill-v1",
           "object": getattr(obj, "name", None), "changed": False}
    if obj is None or obj.type != "MESH" or obj.data is None:
        rep["status"] = "unsupported_object"
        return rep
    mesh = obj.data
    rep["rev"] = mesh.get("xlmt_bind_rev")
    if rep["rev"] not in REV_ACCEPTED:
        rep["status"] = "not_bound"
        return rep
    if mesh.get(RAILS_PROP):
        rep["status"] = "present"
        rep["backfilled"] = bool(mesh.get(BACKFILL_PROP))
        return rep
    from .modifier_library import live_spline_modifiers
    live = live_spline_modifiers(obj)
    rep["live_modifiers"] = len(live)
    if not live:
        rep["status"] = "no_modifier"
        return rep
    guide = guide_from_modifier(live[0])
    rep["guide"] = getattr(guide, "name", None)
    rails = guide_rails(guide)
    if rails is None:
        rep["status"] = "unsupported_guide"
        return rep
    tracks_attr = mesh.attributes.get(TRACK_ATTR)
    size_attr = mesh.attributes.get(RAIL_SIZE_ATTR)
    count_attr = mesh.attributes.get(RAIL_COUNT_ATTR)
    n = len(mesh.vertices)
    if (tracks_attr is None or size_attr is None
            or len(tracks_attr.data) != n or len(size_attr.data) != n):
        rep["status"] = "no_local_fields"
        return rep
    if count_attr is not None and len(count_attr.data) == n:
        stored_counts = {int(count_attr.data[i].value) for i in range(n)}
        stored_counts.discard(0)
        if stored_counts and stored_counts != {len(rails)}:
            rep["status"] = "structure_changed"
            rep["stored_track_counts"] = sorted(stored_counts)
            rep["current_tracks"] = len(rails)
            return rep
    for i in range(n):
        track = int(tracks_attr.data[i].value)
        size = int(size_attr.data[i].value)
        if size <= 0:
            continue
        if not (0 <= track < len(rails)) or len(rails[track]) != size:
            rep["status"] = "structure_changed"
            rep["first_mismatch"] = i
            rep["stored_rail_size"] = size
            rep["current_rail_size"] = (len(rails[track]) if 0 <= track < len(rails)
                                        else None)
            return rep
    before = state_digest(binding_state(obj))
    snap = _snap_payload(rails, tol)
    mesh[RAILS_PROP] = json.dumps(snap, separators=(",", ":"))
    _store_guide_snapshot(mesh, guide.name, rails, tol)
    mesh[BACKFILL_PROP] = 1
    mesh["xlmt_bind_reorder_tracks"] = ""
    after = state_digest(binding_state(obj))
    rep.update({"status": "backfilled", "changed": True, "tracks": len(rails),
                "points": n, "payload_digest_before": before,
                "payload_digest_after": after, "payload_unchanged": before == after,
                "snapshot_tracks": [len(rail) for rail in rails]})
    obj.update_tag()
    return rep
