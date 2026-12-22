import json
def fee(c,p,r=.07): return r*c*p*(1-p)
import math
for p in (.05,.1,.25,.5,.75,.9,.95):
    raw=100*fee(1,p); one=math.ceil(round(raw,8)); h=math.ceil(round(100*fee(100,p),8))/100
    print(p, f'raw {raw:.4f}c, 1-lot ceil {one}c, 100-lot per contract {h:.4f}c, breakeven win {p+raw/100:.4f}, +1c spread {p+raw/100+.01:.4f}; PM .05 {100*fee(1,p,.05):.4f} PM .01 {100*fee(1,p,.01):.4f} PMUS .11 {100*fee(1,p,.11):.4f}')
