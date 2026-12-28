"""Only globally constant FACE classes are safe across approximate curved remeshing."""
from .surface_fallback_v5 import _BUILTIN
from .named_attribute_candidate import run as attribute_run

def run(context, source, algorithm, *args):
 mesh=source.data; uv_names={u.name for u in mesh.uv_layers}
 for a in mesh.attributes:
  if a.domain=="FACE" and a.data_type=="INT" and a.name not in _BUILTIN and a.name not in uv_names:
   values={int(x.value) for x in a.data}
   if len(values)>1:raise ValueError("曲面面分类不是全局同值，无法证明材质分界的精确映射："+a.name)
 return attribute_run(context,source,algorithm,*args)
