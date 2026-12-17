"""Word 97–2003 main document text, not macros/OLE fields. See MS-DOC §2.4.1."""
from pathlib import Path
import sys, io, struct, re
sys.path.append(str(Path(__file__).resolve().parent.parent/'vendor'))

def legacy_word(blob):
    import olefile
    if not olefile.isOleFile(blob):
        raise ValueError("非标准 Word 97–2003 文档，请另存 DOCX。")
    def u16(buf,pos):return struct.unpack_from("<H",buf,pos)[0]
    def u32(buf,pos):return struct.unpack_from("<I",buf,pos)[0]
    with olefile.OleFileIO(io.BytesIO(blob)) as doc:
        if not doc.exists("WordDocument"):raise ValueError("未找到 Word 正文，请另存为 DOCX。")
        wd=doc.openstream("WordDocument").read()
        flags=u16(wd,10)
        if u16(wd,0)!=0xA5EC or u16(wd,2)<0xC1 or flags & 0x8100:
            raise ValueError("加密或过旧的 DOC，需解密后另存 DOCX。")
        offset=34+u16(wd,32)*2
        n=u32(wd,offset+14)
        index=offset+2+u16(wd,offset)*4
        if u16(wd,index)<34 or not (0<n<5_000_000):
            raise ValueError("无法读取 Word 字符位置表。")
        fc,lcb=struct.unpack_from('<II',wd,index+2+8*33)
        ts=doc.openstream('1Table' if flags&0x0200 else '0Table')
        ts.seek(fc);clx=ts.read(min(lcb,4*1024*1024)); k=0
        while k<len(clx) and clx[k]==1: k+=3+u16(clx,k+1)
        if k>=len(clx) or clx[k]!=2: raise ValueError('DOC 分段表不受支持，请另存 DOCX。')
        size=u32(clx,k+1); p=clx[k+5:k+5+size]
        pieces=(size-4)//12
        if len(p)!=size or not 0<pieces<100_000:raise ValueError("DOC 分段表异常。")
        runs=[]
        for i in range(pieces):
            start=u32(p,i*4);end=min(u32(p,i*4+4),n)
            if start>=n:break
            pos=u32(p,4*(pieces+1)+8*i+2)
            zipped=bool(pos&0x40000000);pos &=0x3FFFFFFF
            if end<start:raise ValueError('DOC 字符范围错误。')
            if zipped: text=wd[pos//2:pos//2+end-start].decode('cp1252','replace')
            else:text=wd[pos:pos+2*(end-start)].decode('utf-16le','replace')
            runs.append(text)
    text=''.join(runs)
    # Exclude instructions; keep the visible result of ordinary fields.
    out=[];fields=[]
    for ch in text:
        if ch=='\x13':fields.append(False)
        elif ch=='\x14' and fields:fields[-1]=True
        elif ch=='\x15' and fields:fields.pop()
        elif not fields or (len(fields)<100 and all(fields)):out.append(ch)
    return re.sub('[\x00-\x06\x08\x0e-\x1f]','',''.join(out)).replace('\x07',' | ').replace('\r','\n')
