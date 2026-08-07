import unreal
SF="/mnt/vms/work-mapport/test_kconvex2.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n")
k=unreal.KConvexElem()
m([a for a in dir(k) if not a.startswith("_")])
try:
    import unreal
    m(str(unreal.KConvexElem.static_struct()))
except Exception as e: m("ss %r"%e)
m("done")
