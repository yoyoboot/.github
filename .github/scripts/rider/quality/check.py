from compare import fraction,compare
from plan import check_base
assert fraction([*range(8),*range(5,11)],range(100))==(11,100)
assert fraction([1],[])==(0,0)
a=dict(key="method",files=["a"],value=16,line=5)
b=dict(a,value=20,line=45)
assert compare([b],[a],{"a"},[],True)[0]["before"]==16
assert compare([b],[a],{"a"},[],True)[0]["state"]=="持续"
assert compare([],[a],{"a"},[],True)[0]["state"]=="已恢复"
assert compare([],[a],set(),[],True)[0]["state"]=="未判定"
assert compare([b],[],{"a"},["method"],True)[0]["state"]=="复发"
assert compare([],[a],{"a"},[],False)[0]["state"]=="未判定"
try:
    check_base("HEAD~1","")
except ValueError:
    pass
else:
    raise AssertionError("invalid base")
