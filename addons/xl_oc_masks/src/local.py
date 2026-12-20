def profile(step,prod,sub,f,p,c,u,l,w,h,a,b,far,y0,y1,y2,own,fac,inside,micro,z):
 # Relief of a fillet is mainly determined by the view from the other side.
 arc=prod(step(.787,w,12),step(p,.494,81),step(.565,p,98),step(.243,own,11),step(c,.21,5),step(y0,.161,12),step(.744,y0,9))
 lip=prod(arc,step(.243,w,8),step(.75,y1,7),step(inside,.018,13))
 side=prod(arc,step(y1,.574,7),step(inside,.212,8),step(sub(w,own),.125,8))
 foot=prod(arc,step(.274,w,7),step(y1,.753,7),step(inside,.251,8))
 open_side=prod(arc,step(.234,inside,9),step(.901,y1,8))
 values=[]
 for g in [lip,side,foot,open_side,prod(lip,step(.449,a,12)),prod(side,step(.795,f,8)),prod(side,step(y1,.81,13)),prod(open_side,step(.144,w,9))]:
  values.extend([g,prod(g,sub(f,.62)),prod(g,sub(w,u)),prod(g,sub(fac,w)),prod(g,sub(y1,y0)),prod(g,sub(inside,.33))])
 return values
