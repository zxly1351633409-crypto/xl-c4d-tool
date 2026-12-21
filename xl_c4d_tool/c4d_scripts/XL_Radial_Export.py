"""Cinema 4D Script Manager — export one point carrier and optional field frame."""
import c4d
import json
import math
from pathlib import Path
def vector(v):
    a=[float(v.x),float(v.y),float(v.z)]
    if not all(map(math.isfinite,a)):
        raise ValueError("点或矩阵含非有限值")
    return a

def transform(m):
    axes=[vector(v) for v in (m.v1,m.v2,m.v3,m.off)]
    return {"rows":[list(row) for row in zip(*axes)]+[[0.,0.,0.,1.]]}

def extract(owner,ctrl=None):
    if not isinstance(owner,c4d.PointObject) or not owner.GetPointCount():
        raise ValueError("请选中带点的对象")
    if ctrl is not None and ctrl==owner:
        raise ValueError("请另选一个坐标对象作为域控制器")
    om=owner.GetMg()
    cm=ctrl.GetMg() if ctrl is not None else None
    if cm is not None and abs(cm.v1.Dot(cm.v2.Cross(cm.v3)))<1e-14:
        raise ValueError("域控制器矩阵不可逆")
    rel=(~cm)*om if cm is not None else om
    return dict(id=owner.GetName().strip() or "C4D",use_none_controller=ctrl is None,
                points_local=[vector(v) for v in owner.GetAllPoints()],
                owner_to_controller=transform(rel),owner=dict(mg=transform(om)),
                field_controller=dict(mg=transform(cm)) if cm is not None else None,
                bridge="xl-radial-c4d-1")

def main():
    try:
        sel=doc.GetActiveObjects(c4d.GETACTIVEOBJECTFLAGS_SELECTIONORDER|c4d.GETACTIVEOBJECTFLAGS_CHILDREN)
        if len(sel) not in (1,2):
            raise ValueError("先选载体，需要域控制器时再加选控制器。仅选载体将使用世界坐标。")
        item=extract(*sel)
        out=c4d.storage.SaveDialog(title="导出 XL 径向坐标",force_suffix="json")
        if not out:return
        path=Path(out)
        if path.suffix.lower()!=".json":path=path.with_suffix(".json")
        payload=json.dumps(item,ensure_ascii=False,allow_nan=False,indent=1).encode("utf8")
        if len(payload)>16*1024*1024:raise ValueError("文件大于 XL 坐标导入上限 16 MiB")
        with path.open("xb") as f:f.write(payload)
        c4d.gui.MessageDialog("已导出 %d 个点。在 XL 面板导入径向原始坐标，可直接新建载体。"%len(item["points_local"]))
    except FileExistsError:
        c4d.gui.MessageDialog("文件已存在。请换一个文件名，原文件未更改。")
    except (ValueError,OSError,TypeError) as exc:
        c4d.gui.MessageDialog(str(exc))
if __name__=="__main__":main()
