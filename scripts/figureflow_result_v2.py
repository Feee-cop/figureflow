
"""Validation for an exact, editable PPTX transported in a FigureFlow result JSON."""
import base64, binascii, hashlib, io, re, zipfile
from xml.etree import ElementTree as ET
MAX_RESULT_V2 = 16 * 1024 * 1024
MAX_PPTX = 11 * 1024 * 1024
MAX_EXPANDED = 72 * 1024 * 1024
HEX = re.compile(r"[0-9a-f]{64}")
JOB = re.compile(r"ffj_[0-9a-f]{32}")
MAIN = "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
R = "{http://schemas.openxmlformats.org/package/2006/relationships}"
PKG = "{http://schemas.openxmlformats.org/package/2006/content-types}"

def _need(ok, text):
    if not ok:
        raise ValueError(text)

def _xml(raw):
    _need(len(raw) <= 2*1024*1024 and not re.search(rb"<!\s*(DOCTYPE|ENTITY)", raw,re.I), "PPTX XML 安全检查失败")
    try:
        return ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError("PPTX XML 无效") from exc

def inspect_pptx(raw, page_count):
    _need(isinstance(raw,bytes) and 0<len(raw)<=MAX_PPTX, "PPTX 超出大小限制")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            ii=z.infolist(); paths=[p.filename for p in ii]
            _need(len(paths)<=1600 and len(set(p.casefold() for p in paths))==len(paths)
                  and sum(p.file_size for p in ii)<=MAX_EXPANDED, "PPTX 包超限或文件重复")
            for p in ii:
                name=p.filename
                _need(not p.is_dir() and len(name)<=230 and "\\" not in name and ":" not in name
                      and all(t not in ("",".","..") for t in name.split("/"))
                      and not (p.flag_bits & 1) and p.compress_type in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED)
                      and p.file_size<=MAX_PPTX, "PPTX 包含不允许的记录")
                lower=name.casefold()
                _need(not any(q in lower for q in ("vbaproject","vba","activex","embeddings","customxml","oleobject","macros"))
                      and not lower.endswith((".exe",".js",".dll",".vbs")), "PPTX 含宏或嵌入对象")
                if lower.endswith(".bin"):
                    _need(lower=="ppt/printersettings/printersettings1.bin" and p.file_size<65536 and
                          hashlib.sha256(z.read(p)).hexdigest()=="d7768f87e07d29634782e448ece1cddd05a52b9499254222b1190bc8f6dc579e", "PPTX 含未认可的二进制内容")
            _need({"[Content_Types].xml","_rels/.rels","ppt/presentation.xml"}<=set(paths),"PPTX 文件结构无效")
            ct=_xml(z.read("[Content_Types].xml"))
            _need(any(x.tag==PKG+"Override" and x.get("PartName")=="/ppt/presentation.xml" and x.get("ContentType")==MAIN for x in ct), "不是普通可编辑 PPTX")
            for name in paths:
                if not name.endswith(".rels"):continue
                for relationship in _xml(z.read(name)):
                    target=relationship.get("Target","")
                    _need(relationship.tag==R+"Relationship" and relationship.get("TargetMode","Internal")=="Internal"
                          and not re.match(r"^[A-Za-z][A-Za-z0-9+.\-]*:",target)
                          and not target.startswith("//") and relationship.get("Type","").lower().rsplit("/",1)[-1] not in {"oleobject","package","activex","activexcontrol","vbaproject","control"}, "PPTX 不允许外链或活动对象")
            deck=_xml(z.read("ppt/presentation.xml"))
            slide_nodes=deck.findall(f"{P}sldIdLst/{P}sldId")
            slide_parts=[x for x in paths if re.fullmatch(r"ppt/slides/slide[1-9][0-9]*\.xml",x)]
            _need(len(slide_nodes)==len(slide_parts)==page_count, "PPTX 页数与订单不符")
            for p in ii:
                with z.open(p) as f:
                    while f.read(128*1024):pass
    except (zipfile.BadZipFile,NotImplementedError,OSError,KeyError,RuntimeError) as exc:
        raise ValueError("PPTX 压缩结构无效") from exc

def decode_result(doc, job_id, page_count):
    _need(isinstance(doc,dict) and set(doc)=={"schema","job_id","format","page_count","sha256","content_b64"}
          and type(doc["schema"]) is int and doc["schema"]==2 and doc["format"]=="pptx"
          and isinstance(job_id,str) and JOB.fullmatch(job_id) and doc["job_id"]==job_id
          and type(doc["page_count"]) is int and type(page_count) is int and 1<=page_count<=100 and doc["page_count"]==page_count,
          "成品 JSON 与任务不匹配")
    c=doc["content_b64"];s=doc["sha256"]
    _need(isinstance(c,str) and 0<len(c)<=4*((MAX_PPTX+2)//3) and isinstance(s,str) and HEX.fullmatch(s),"成品数据格式或大小无效")
    try: raw=base64.b64decode(c,validate=True)
    except (ValueError,binascii.Error) as exc:raise ValueError("图片随 PPTX 封装的 Base64 数据无效") from exc
    _need(base64.b64encode(raw).decode("ascii")==c and hashlib.sha256(raw).hexdigest()==s,"成品文件指纹不一致")
    inspect_pptx(raw,page_count)
    return raw
