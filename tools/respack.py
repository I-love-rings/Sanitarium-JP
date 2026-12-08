import struct
def read_pack(path):
    d=open(path,'rb').read()
    n=struct.unpack_from('<I',d,0)[0]
    offs=list(struct.unpack_from('<%dI'%n,d,4))+[len(d)]
    out=[]
    for i in range(n):
        a,b=offs[i],offs[i+1]
        if b==0: b=len(d)
        out.append(d[a:b])
    return out
