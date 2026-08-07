import unreal
SF="/mnt/vms/work-mapport/test_kconvex3.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n")
k=unreal.KConvexElem()
txt="(VertexData=((X=0.0,Y=0.0,Z=0.0),(X=100.0,Y=0.0,Z=0.0),(X=0.0,Y=100.0,Z=0.0),(X=0.0,Y=0.0,Z=100.0)))"
try:
    ok=k.import_text(txt)
    m("import_text -> %s" % ok)
    m("export: %s" % k.export_text()[:300])
except Exception as e:
    m("FAIL %r" % e)
m("done")
