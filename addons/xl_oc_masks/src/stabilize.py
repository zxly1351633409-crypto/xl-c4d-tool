def seal(step,prod,sub,f,p,c,u,l,w,h,a,b,far,y0,y1,y2,own,fac,inside,micro,z):
 # The near and far cones of a shallow cavity can disagree on rare rays.
 # Keep the farther cone for classification if the opposing wall is solid.
 disk=prod(step(p,.518,220),step(.539,p,125),step(y1,.624,14),step(.281,y0,15),step(.349,a,14),step(fac,.158,15),step(y2,.865,11),step(.142,u,12),step(.487,w,12),step(l,.036,18),step(own,.033,20),step(.286,inside,11))
 shallow=prod(disk,step(.832,f,10),sub(.88,f))
 # A thin lip can leave an open forward ray while the opposite side is closed.
 edge=prod(step(.522,p,91),step(p,.476,95),step(a,.922,15),step(y0,.908,13),step(.09,u,15),step(own,.548,12),step(sub(own,l),.115,9),step(inside,.186,9),step(.784,f,9),step(.21,c,9),step(.758,w,15))
 under=prod(edge,sub(.83,f))
 # Round the transition into close overlapping walls. Avoid the exposed rim.
 corner=prod(step(p,.51,120),step(.547,p,119),step(.784,a,11),step(y1,.688,10),step(.730,y0,10),step(w,.784,12),step(l,.417,9),step(u,.233,8),step(inside,.174,10),step(sub(w,own),.176,9))
 deep=prod(corner,step(c,.681,5),step(.901,f,15),step(fac,.776,10),sub(.937,f))
 # Restrict shoulder damping to solid, exposed lips between the two radii.
 shoulder=prod(step(p,.513,102),step(.54,p,135),step(.60,y0,11),step(.689,w,13),step(w,.386,12),step(own,.322,12),step(y1,.662,11),step(.247,inside,11),step(.793,f,17),sub(.852,f))
 balance=prod(disk,step(f,.833,17),step(.41,w,11))
 step_light=prod(balance,step(c,.11,5))
 # A near-wall miss can also happen across a slanted lip. Only add the
 # part not already covered by the shallow response. When the inward
 # cones separate too quickly, the far occluder is a different wall.
 lip=prod(step(p,.517,210),step(.539,p,153),step(y1,.661,14),step(.41,y0,15),
          step(.477,a,12),step(fac,.085,15),step(y2,.911,14),step(.502,u,11),
          step(.64,w,12),step(l,.011,20),step(own,.011,20),step(.288,inside,15),
          step(.76,f,12),step(f,.36,12))
 gap=sub(prod(sub(.875,f),lip,.65),prod(shallow,.54))
 support=prod(('MAXIMUM',gap,0.),sub(1.,step(sub(b,a),.64,12)))
 enclosed=prod(step(p,.513,160),step(.544,p,128),step(y2,.882,12),step(.666,a,11),
               step(y1,.784,12),step(w,.799,12),step(l,.513,9),step(u,.29,8),
               step(inside,.245,10),step(fac,.80,10),step(.902,f,13),step(f,.73,14),
               step(own,.087,12),sub(.954,f))
 # At a slanted rim, use the separation of the two inward cones to
 # suppress bright misses only on facets with strong wall contact.
 oblique=prod(step(p,.516,160),step(.54,p,170),step(fac,.526,14),step(c,.37,5),step(y1,.74,14),step(.916,y1,15),step(y2,.897,12),step(w,.49,10),step(.811,w,11),step(own,.43,12),step(.5,y0,11),step(.49,a,14),step(.27,inside,12),step(.879,f,15),sub(.91,f))
 return [shallow,under,deep,shoulder,balance,step_light,support,enclosed,oblique]
