"""Maximum cardinality matching for an undirected graph; pure Python."""
from collections import deque
def maximum_matching(n,edges):
 graph=[[] for _ in range(n)]
 for a,b in edges:
  if a==b or not (0<=a<n and 0<=b<n):raise ValueError('invalid edge')
  graph[a].append(b);graph[b].append(a)
 mate=[-1]*n
 def augment(root):
  parent=[-1]*n;base=list(range(n));seen=[False]*n;queue=deque([root]);seen[root]=True
  def lca(a,b):
   chain=[False]*n
   while True:
    a=base[a];chain[a]=True
    if mate[a]<0:break
    a=parent[mate[a]]
   while True:
    b=base[b]
    if chain[b]:return b
    b=parent[mate[b]]
  def mark(v,b,child,blossom):
   while base[v]!=b:
    blossom[base[v]]=blossom[base[mate[v]]]=True;parent[v]=child;child=mate[v];v=parent[mate[v]]
  while queue:
   v=queue.popleft()
   for u in graph[v]:
    if base[v]==base[u] or mate[v]==u:continue
    if u==root or (mate[u]>=0 and parent[mate[u]]>=0):
     b=lca(v,u);blossom=[False]*n;mark(v,b,u,blossom);mark(u,b,v,blossom)
     for i in range(n):
      if blossom[base[i]]:
       base[i]=b
       if not seen[i]:seen[i]=True;queue.append(i)
    elif parent[u]<0:
     parent[u]=v
     if mate[u]<0:
      while u>=0:
       pv=parent[u];next_u=mate[pv] if pv>=0 else -1;mate[u]=pv
       if pv>=0:mate[pv]=u
       u=next_u
      return True
     u=mate[u]
     if not seen[u]:seen[u]=True;queue.append(u)
  return False
 for v in range(n):
  if mate[v]<0:augment(v)
 return [(v,mate[v]) for v in range(n) if mate[v]>v]
