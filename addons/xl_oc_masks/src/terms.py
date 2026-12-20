def thread(step,prod,sub,f,p,c,u,l,w,h,a,b,far,y0,y1,y2,own,fac,inside,micro,z):
 # Fibre contact detail. Separate the two sides of the crossing by the
 # change between immediate and wider visibility in the surface frame.
 rim=prod(z,step(.32,inside,7),step(b,.844,10),step(a,.60,9))
 active=prod(rim,step(f,.51,4.5))
 strong=prod(rim,step(f,.69,6.7))
 lit=prod(rim,step(.39,f,5))
 shadow=prod(rim,step(h,.40,6))
 slope=prod(rim,step(sub(w,fac),.022,10))
 normal=prod(rim,step(sub(fac,w),.022,10))
 values=[]
 for gate in (rim,active,strong,lit,shadow,slope,normal,prod(rim,step(inside,.31,5))):
  values.extend([gate,prod(gate,sub(f,.55)),prod(gate,sub(h,l)),prod(gate,sub(w,fac)),prod(gate,sub(a,.84)),prod(gate,sub(micro,.45))])
 return values
