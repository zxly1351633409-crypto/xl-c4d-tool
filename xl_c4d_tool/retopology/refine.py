"""Additional controls for difficult areas. The original CHART verifier is the acceptance gate."""
from collections import defaultdict
from . import charts

def augment(source,features,info):
    # Orientation folds are not always UV splits. Preserve them as guides
    # only, without fabricating a UV seam or changing the source mesh.
    sides,cuts=info
    src_signs=defaultdict(set)
    source.calc_loop_triangles()
    for k,layer in enumerate(source.uv_layers):
        for t in source.loop_triangles:
            a,b,c=[layer.data[i].uv for i in t.loops]
            area=(b-a).cross(c-a)
            src_signs[t.polygon_index].add((k,0 if abs(area)<1e-10 else (1 if area>0 else -1)))
    folds={key for key,rows in sides.items() if len(rows)==2 and src_signs[rows[0][0]]!=src_signs[rows[1][0]]}
    features.update(sides)
    return dict(folds=len(folds),guides=len(features))


def improve(source,mesh,xyz,limit,info,tree,*,adjust_volume=True,adjust_flow=True,repair_guard=None):
    """Return a separately checked mesh, or leave the accepted input untouched."""
    import numpy as np
    import bpy
    from . import shape
    if repair_guard is None and not all(len(f.vertices)==4 for f in mesh.polygons):
        return mesh,None,dict(skipped="non-quad")
    dst,lines=charts.boundaries(mesh)
    locked={i for key in lines for i in key}
    for key,rows in dst.items():
        if len(rows)!=2 or mesh.polygons[rows[0][0]].normal.dot(mesh.polygons[rows[1][0]].normal)<.86:
            locked.update(key)
    v=np.array([tuple(q.co) for q in mesh.vertices],dtype=float)
    faces=[tuple(q.vertices) for q in mesh.polygons]
    f=np.array([face for face in faces if len(face)==4])
    if not len(f):
        return mesh,None,dict(skipped='no quads')
    if repair_guard is not None:
        locked.update(repair_guard)
        locked.update(i for face in faces if len(face)!=4 for i in face)
    fixed=sorted(locked)
    original=shape.stats(v,f)
    log=dict(before=original,locked=len(fixed))
    bv,tris=tree
    normals=np.array([tuple(pt.normal) for pt in mesh.vertices])
    def project(ids,points):
        # Local tangent proposals keep the optimiser off competing thin
        # sheets. The independent spatial and chart tests are run below.
        return points-normals[ids]*shape.dots(points-v[ids],normals[ids])[:,None]
    if repair_guard is not None:
        x=shape.repair(v,f,fixed,project)
    else:
        x=shape.redistribute(v,f,fixed,project) if adjust_flow else v
    if adjust_volume and not any(len(rows)!=2 for rows in info[0].values()):
        volume=sum(xyz[a].dot(xyz[b].cross(xyz[c])) for a,b,c in (t.vertices for t in tris))/6.
        log['reference_volume']=volume
        x=shape.restore(x,f,fixed,volume,limit)
    if not np.isfinite(x).all():
        return mesh,None,dict(log,skipped='修形提议含非有限值')
    if np.max(shape.lengths(x-v))<1e-7:
        return mesh,None,dict(log,skipped='no improvement')
    trial=bpy.data.meshes.new('XL_refine_check')
    keep=False
    try:
        trial.from_pydata(x.tolist(),[],faces)
        trial.update()
        for mat in mesh.materials:
            trial.materials.append(mat)
        if any(a.normal.dot(b.normal)<.9 for a,b in zip(mesh.polygons,trial.polygons)):
            raise ValueError("局部法线变化过大")
        report=charts.transport(source,trial,xyz,limit,info,tree)
        if charts.boundaries(trial)[1]!=lines or any(a.material_index!=b.material_index for a,b in zip(mesh.polygons,trial.polygons)):
            raise ValueError("优化影响材质或接缝")
        x=np.array([tuple(q.co) for q in trial.vertices],dtype=float)
        after=shape.stats(x,f)
        if not np.array_equal(x[fixed],v[fixed]):
            raise ValueError('锁定边界被移动')
        if repair_guard is not None:
            def concave(points):
                corners=points[f]
                normal=shape.unit(np.cross(corners[:,2]-corners[:,0],corners[:,3]-corners[:,1]))
                _,a,b,_=shape.corners(points,f)
                return int((shape.dots(normal[:,None,:],np.cross(a,b))<0).sum())
            for row,positions in ((original,v),(after,x)):
                row['concave']=concave(positions)
                angles=np.rad2deg(np.arccos(shape.corners(positions,f)[3]))
                row['narrow']=int((angles<15).sum())
                row['flat']=int((angles>179).sum())
            # Mixed/open regions have no meaningful enclosed quad-only volume.
            for row in (original,after):row.pop('volume')
            if (after['min_angle']<original['min_angle'] or after['max_angle']>original['max_angle']
                    or after['concave']>original['concave'] or after['extreme']>=original['extreme']
                    or after['narrow']>original['narrow'] or after['flat']>original['flat']):
                raise ValueError("极端面角未充分改善")
        if after['min_angle']<original['min_angle']-1. or after['max_angle']>original['max_angle']+1.:
            raise ValueError("优化恶化极端面角")
        log.update(after=after,moved=int(np.sum(shape.lengths(x-v)>1e-7)),max_move=float(max(shape.lengths(x-v))))
        keep=True
        return trial,report,log
    except ValueError as exc:
        return mesh,None,dict(log,skipped=str(exc))
    finally:
        if not keep:
            bpy.data.meshes.remove(trial)
