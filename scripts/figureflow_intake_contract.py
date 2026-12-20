"""FigureFlow portable intake transfer format: independent of either local PPT Skill."""
import hashlib
import math
import re

SHA=re.compile(r"[0-9a-f]{64}")
ASSET=re.compile(r"assets/[A-Za-z0-9][A-Za-z0-9_.-]{0,119}\.(?:png|jpg|jpeg)")
EID=re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}")
KINDS={"method","figure","result","background","discussion"}
EXTRA={"figure","panel","crop","measure","comparison","value","unit","sample_context","condition","locator","uncertainty"}

def require(ok,msg):
    if not ok:raise ValueError(msg)
def obj(x,keys,optional=()):
    return isinstance(x,dict) and set(keys)<=set(x)<=set(keys)|set(optional)
def tx(x,limit=500):
    return isinstance(x,str) and 0<len(x.strip())<=limit and len(x)<=limit
def fingerprint(b):
    return hashlib.sha256(b).hexdigest()

def validate_meta(m, fingerprints=None):
    """Old manifests remain accepted. For new intake check scope, hashes and exact membership."""
    rec=m.get("intake")
    if "intake" not in m:return
    require(obj(rec,{"schema","paper_sha256","crops","evidence"}) and type(rec["schema"]) is int and rec["schema"]==1
            and isinstance(rec["paper_sha256"],str) and SHA.fullmatch(rec["paper_sha256"]),
            "取证包版本或论文指纹无效")
    assets={x["file"] for x in m["figures"]}
    if fingerprints is not None:
        require(rec["paper_sha256"]==fingerprints.get("paper.pdf"),"PDF 已与取证记录不一致")
    crops=rec["crops"]
    require(isinstance(crops,list) and len(crops)==len(assets),"裁图取证须覆盖全部提交图件")
    seen={}
    for row in crops:
        require(obj(row,{"file","panel","pdf_page","pdf_box","dpi","sha256","reviewer","review_note"}) and
                tx(row["file"],145) and bool(ASSET.fullmatch(row["file"])) and row["file"] in assets and row["file"] not in seen
                and tx(row["panel"],140) and type(row["pdf_page"]) is int and 1<=row["pdf_page"]<=5000
                and type(row["dpi"]) is int and row["dpi"] in (216,300,432,600,900)
                and isinstance(row["sha256"],str) and SHA.fullmatch(row["sha256"]) and tx(row["reviewer"],100) and tx(row["review_note"],600),
                "裁图缺真实出处、核看记录或有效文件指纹")
        b=row["pdf_box"]
        require(isinstance(b,list) and len(b)==4 and all(type(v) in (int,float) and 0<=v<=20000 and math.isfinite(v) for v in b)
                and b[2]>b[0] and b[3]>b[1],"裁图须有有效的 PDF 页坐标")
        if fingerprints is not None:
            require(fingerprints.get(row["file"])==row["sha256"],"图件已与裁图取证记录不一致")
        seen[row["file"]]=row
    ledger=rec["evidence"]
    require(obj(ledger,{"schema","items"}) and type(ledger["schema"]) is int and ledger["schema"]==1
            and isinstance(ledger["items"],list) and 1<=len(ledger["items"])<=160,"须提交有效的原文证据清单")
    ids=set(); linked=set()
    for row in ledger["items"]:
        require(obj(row,{"id","kind","pdf_page","source_fragment"},EXTRA)
                and tx(row["id"],48) and EID.fullmatch(row["id"]) and row["id"] not in ids
                and isinstance(row["kind"],str) and row["kind"] in KINDS
                and type(row["pdf_page"]) is int and 1<=row["pdf_page"]<=5000
                and tx(row["source_fragment"],2200)
                and all(tx(row[key],500) for key in EXTRA.intersection(row)),
                "证据条目须含标识、PDF 页和原文定位，不能包含排版字段")
        ids.add(row["id"])
        if "crop" in row:
            require(row["crop"] in seen,"证据引用必须是本单提交的原图")
            linked.add(row["crop"])
    require(linked==assets,"每张提交图须对应至少一条作者原文或图注记录")
