"""Regular toroidal quad-band reconstruction preserving source UV parameterization.
NORMAL is an explicitly approximate geometry mode, not C4D parity.
"""
import bpy,math
from mathutils import Vector
from .ring_grid_topology import identify,seam_rows
from .curved_reduction_v4 import _check_attrs,_check_intersections
from .planar_reduction_v2 import _tree,_uv_at,_topo
from .adjacent_collision_guard import check as check_adjacent
from .nonadjacent_coplanar_guard import check as check_coplanar
from .branch_quality_candidate import check_near

def _uv(mesh,face_index,vert,layer):
 p=mesh.polygons[face_index]
 for li in p.loop_indices:
  if mesh.loops[li].vertex_index==vert:return layer.data[li].uv.copy()
 raise ValueError('参数化面角不存在')

def _compare(a,b):
 if [u.name for u in a.uv_layers]!=[u.name for u in b.uv_layers]:raise ValueError('UV 图层不一致')
 trees=[_tree(a),_tree(b)];dist=uvdist=angle=0.0;count=0
 for src,dst,(_,tris),(tree,other) in ((a,b,trees[0],trees[1]),(b,a,trees[1],trees[0])):
  for tri in tris:
   xyz=[src.vertices[i].co for i in tri.vertices];normal=(xyz[1]-xyz[0]).cross(xyz[2]-xyz[0]).normalized()
   for wa,wb,wc in ((.211,.307,.482),(.67,.19,.14),(.13,.71,.16)):
    p=xyz[0]*wa+xyz[1]*wb+xyz[2]*wc;hit=tree.find_nearest(p)
    if hit is None:raise ValueError('表面采样失败')
    q,n,index,d=hit;target=other[index];dist=max(dist,d);angle=max(angle,math.degrees(math.acos(max(-1,min(1,normal.dot(n))))))
    if src.polygons[tri.polygon_index].material_index!=dst.polygons[target.polygon_index].material_index:raise ValueError('材质分区改变')
    for layer in src.uv_layers:uvdist=max(uvdist,(_uv_at(src,tri,p,layer)-_uv_at(dst,target,q,dst.uv_layers[layer.name])).length)
    count+=1
 return {'max_surface_distance':dist,'max_normal_angle_degrees':angle,'max_nearest_uv_distance':uvdist,'samples':count}

def build(source,major_target,mode='STRICT',direction='AUTO'):
 if source.type!='MESH' or source.modifiers or source.data.shape_keys or len(source.vertex_groups):raise ValueError('仅支持无修改器、顶点组或形态键的网格')
 transform=source.matrix_world.to_3x3();scales=[transform.col[i].length for i in range(3)]
 if min(scales)<1e-10 or max(scales)/min(scales)>1.000001 or any(abs(transform.col[i].normalized().dot(transform.col[j].normalized()))>1e-6 for i in range(3) for j in range(i)):raise ValueError('仅支持均匀无剪切对象变换')
 mesh=source.data;_check_attrs(mesh);_check_intersections(mesh);check_adjacent(mesh);check_coplanar(mesh);check_near(mesh)
 if mode not in ('STRICT','NORMAL'):raise ValueError('模式无效')
 rows,faces=identify(mesh,direction);major,minor=len(rows),len(rows[0]);seam_major,seam_minor=seam_rows(mesh,rows,faces)
 shift_i=seam_major[0] if seam_major else 0;shift_j=seam_minor[0] if seam_minor else 0
 rows=rows[shift_i:]+rows[:shift_i];faces=faces[shift_i:]+faces[:shift_i];rows=[r[shift_j:]+r[:shift_j] for r in rows];faces=[r[shift_j:]+r[:shift_j] for r in faces]
 k=int(major_target)
 if k<4 or k>=major:raise ValueError('目标主环数需介于 4 与原环数之间')
 srcflags={tuple(sorted(e.vertices)):(e.use_edge_sharp,e.use_seam) for e in mesh.edges};required={0}|{(i-shift_i)%major for i in seam_major}
 for i in range(major):
  for j in range(minor):
   prev=mesh.polygons[faces[(i-1)%major][j]];cur=mesh.polygons[faces[i][j]];edge=tuple(sorted((rows[i][j],rows[i][(j+1)%minor])))
   if prev.material_index!=cur.material_index or prev.use_smooth!=cur.use_smooth or any(srcflags[edge]):required.add(i)
 if len(required)>k:raise ValueError('目标环数不足以保留全部 UV、材质或硬边边界')
 selected=set(round(i*major/k) for i in range(k))|required
 while len(selected)>k:
  ordered=sorted(selected);removable=[x for x in ordered if x not in required]
  if not removable:raise ValueError('无法保留必要边界并达到目标')
  def cost(x):
   i=ordered.index(x);return ((ordered[(i+1)%len(ordered)]-ordered[(i-1)%len(ordered)])%major,x)
  selected.remove(min(removable,key=cost))
 selected=sorted(selected);ends=selected[1:]+[major]
 if len(selected)!=k or selected[0]!=0:raise ValueError('目标环分配异常')
 vertices=[tuple(mesh.vertices[rows[i][j]].co) for i in selected for j in range(minor)];outfaces=[];mats=[];smooth=[];uvrows=[];edgeflags={};uvmax=0.0;wallmax=0.0
 def outid(i,j):return i*minor+(j%minor)
 source_face=mesh.polygons[faces[0][0]];order=list(source_face.vertices);v00=rows[0][0];v10=rows[1][0];reverse=order[(order.index(v00)+1)%4]!=v10
 for x,(i0,i1) in enumerate(zip(selected,ends)):
  ni=(x+1)%k;length=i1-i0
  for j in range(minor):
   j1=(j+1)%minor;v00=rows[i0][j];v10=rows[i1%major][j];v11=rows[i1%major][j1];v01=rows[i0][j1];q=[outid(x,j),outid(ni,j),outid(ni,j1),outid(x,j1)];fids=[faces[z%major][j] for z in range(i0,i1)];ps=[mesh.polygons[f] for f in fids]
   if any(p.material_index!=ps[0].material_index or p.use_smooth!=ps[0].use_smooth for p in ps):raise ValueError('重建跨越材质或平滑边界')
   corner_uv=[]
   for layer in mesh.uv_layers:
    u00=_uv(mesh,fids[0],v00,layer);u10=_uv(mesh,fids[-1],v10,layer);u11=_uv(mesh,fids[-1],v11,layer);u01=_uv(mesh,fids[0],v01,layer)
    for z,fi in enumerate(fids):
     for side,v in ((0,rows[(i0+z)%major][j]),(1,rows[(i0+z+1)%major][j]),(2,rows[(i0+z+1)%major][j1]),(3,rows[(i0+z)%major][j1])):
      alpha=(z+(1 if side in (1,2) else 0))/length;want=(u00.lerp(u10,alpha) if side in (0,1) else u01.lerp(u11,alpha));uvmax=max(uvmax,(_uv(mesh,fi,v,layer)-want).length)
    corner_uv.append([u00,u10,u11,u01])
   if minor%2==0:
    opp=(j+minor//2)%minor
    for z in range(length+1):
     alpha=z/length;v=rows[(i0+z)%major][j];w=rows[(i0+z)%major][opp];a=mesh.vertices[rows[i0][j]].co.lerp(mesh.vertices[rows[i1%major][j]].co,alpha);b=mesh.vertices[rows[i0][opp]].co.lerp(mesh.vertices[rows[i1%major][opp]].co,alpha);orig=(mesh.vertices[v].co-mesh.vertices[w].co).length;out=(a-b).length
     if orig<=1e-10:raise ValueError('截面厚度无效')
     wallmax=max(wallmax,abs(out-orig)/orig)
   minor_key=tuple(sorted((v00,v01)));edgeflags[tuple(sorted((outid(x,j),outid(x,j1))))]=srcflags[minor_key]
   chain=[srcflags[tuple(sorted((rows[z%major][j],rows[(z+1)%major][j])))] for z in range(i0,i1)]
   if any(p!=chain[0] for p in chain):raise ValueError('重建跨越锐边或接缝变化')
   edgeflags[tuple(sorted((outid(x,j),outid(ni,j))))]=chain[0]
   if reverse:q=[q[0],q[3],q[2],q[1]];corner_uv=[[u[0],u[3],u[2],u[1]] for u in corner_uv]
   outfaces.append(q);mats.append(ps[0].material_index);smooth.append(ps[0].use_smooth);uvrows.append(corner_uv)
 if uvmax>1e-5:raise ValueError(f'原参数化 UV 偏差 {uvmax:.7g} 超限')
 if minor%2 or wallmax>.02:raise ValueError(f'截面厚度变化 {wallmax:.3%} 超限或截面奇数')
 result=bpy.data.meshes.new(mesh.name+'_环带重构')
 try:
  result.from_pydata(vertices,[],outfaces);result.update()
  for mat in mesh.materials:result.materials.append(mat)
  for p,mi,sm in zip(result.polygons,mats,smooth):p.material_index=mi;p.use_smooth=sm
  for li,layer in enumerate(mesh.uv_layers):
   dest=result.uv_layers.new(name=layer.name);dest.active_render=layer.active_render
   for p,perlayer in zip(result.polygons,uvrows):
    for loop,uv in zip(p.loop_indices,perlayer[li]):dest.data[loop].uv=uv
  if mesh.uv_layers:result.uv_layers.active_index=mesh.uv_layers.active_index
  for e in result.edges:
   flags=edgeflags.get(tuple(sorted(e.vertices)))
   if flags is None:raise ValueError('边属性映射失败')
   e.use_edge_sharp,e.use_seam=flags
  t0,v0=_topo(mesh);t1,v1=_topo(result)
  if t0!=t1 or abs(v1-v0)>v0*.02:raise ValueError('拓扑或体积变化超过 2%')
  checkrows,checkfaces=identify(result, "A" if k==minor else "AUTO");new_seams=seam_rows(result,checkrows,checkfaces)
  if sorted(map(len,new_seams))!=sorted((len(seam_major),len(seam_minor))):raise ValueError('UV 接缝拓扑变化')
  _check_intersections(result);adj=check_adjacent(result);cop=check_coplanar(result);near=check_near(result)
  comparison=_compare(mesh,result);span=max(max(v.co[i] for v in mesh.vertices)-min(v.co[i] for v in mesh.vertices) for i in range(3));surface_limit=span*(.001 if mode=='STRICT' else .005)
  if comparison['max_surface_distance']>surface_limit:raise ValueError(f'表面偏差 {comparison["max_surface_distance"]:.7g} 超过 {surface_limit:.7g}')
  if comparison['max_normal_angle_degrees']>8:raise ValueError('法线偏差超过 8°')
  uv_limit=1e-5 if mode=='STRICT' else .005
  if comparison['max_nearest_uv_distance']>uv_limit:raise ValueError(f'最近点 UV 差 {comparison["max_nearest_uv_distance"]:.7g} 超过 {uv_limit:.7g}')
  evidence={'mode':mode,'source_major':major,'output_major':k,'minor_segments':minor,'source_faces':len(mesh.polygons),'output_faces':len(result.polygons),'source_vertices':len(mesh.vertices),'output_vertices':len(result.vertices),'major_seams':seam_major,'minor_seams':seam_minor,'mandatory_rows':sorted(required),'output_seam_counts':[len(x) for x in new_seams],'max_parameter_uv_error':uvmax,'max_cross_section_wall_relative_change':wallmax,'volume_before':v0,'volume_after':v1,'surface_limit':surface_limit,'nearest_uv_limit':uv_limit,'comparison':comparison,'adjacent':adj,'coplanar':cop,'near':near}
  return result,evidence
 except Exception:
  if result.users==0:bpy.data.meshes.remove(result)
  raise




