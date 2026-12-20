#!/usr/bin/env python3
"""Local-only, source-bound PDF panel extraction for the FigureFlow evidence handoff.

Adapted from scientific-paper-ppt precision_crop.py and DeepSeek's precision-panels
workflow: visual-page point geometry, unannotated same-source rendering, and
ink/partial-word edge diagnostics. No local engine dependency or auto-expansion.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import tempfile

import pymupdf as pdf

CROP_DPIS = (216, 300, 432, 600, 900)
PREVIEW_DPIS = (72, 144, 216)
ASSET = re.compile(r"assets/[a-zA-Z0-9][a-zA-Z0-9_.-]{0,119}\.png")
SHA = re.compile(r"[0-9a-f]{64}")
MAX_SPEC = 128 * 1024
MAX_PAPER = 35 * 1024**2
MAX_IMAGE = 12 * 1024**2
MAX_PIXELS = 24_000_000
MAX_EXPANDED = 64 * 1024**2
COORDINATES = "rotated-visual-page-top-left-points"
SIDE_NAMES = ("left", "top", "right", "bottom")


def need(value, reason):
    if not value:
        raise ValueError(reason)


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def number(x):
    return type(x) in (int, float) and abs(x) < 1e8 and math.isfinite(x)


def local(p, existing):
    p = Path(p)
    need(not any(str(x).startswith(("//", "\\\\")) for x in (p, p.resolve())),
         "只接受本机路径，不访问网络共享")
    if existing:
        need(p.is_file() and not p.is_symlink(), "缺本机源文件或源是符号链接")
    else:
        need(p.parent.is_dir() and not p.exists() and not p.is_symlink(),
             "输出目标须不存在，且父目录已存在；请另选新版本路径")
    return p


def read_bounded(path, limit):
    with local(path, True).open("rb") as f:
        raw = f.read(limit + 1)
    need(0 < len(raw) <= limit, "输入为空或超过大小上限")
    return raw


def json_read(raw):
    def unique(pairs):
        obj = {}
        for k, v in pairs:
            need(k not in obj, "JSON 字段不能重复")
            obj[k] = v
        return obj
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)


def dump(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")


def write_new(path, raw):
    with Path(path).open("xb") as f:
        f.write(raw)


def open_pdf(raw):
    need(raw.startswith(b"%PDF-"), "只接受原始 PDF 文件")
    doc = pdf.open(stream=raw, filetype="pdf")
    if not doc.is_pdf or doc.needs_pass or not len(doc):
        doc.close()
        raise ValueError("PDF 必须可直接读取且至少有一页")
    return doc


def page_at(doc, number):
    need(type(number) is int and 1 <= number <= len(doc), "PDF 页码从 1 开始且不能超出文件页数")
    return doc[number - 1]


def geometry(page, values):
    bounds = page.rect
    need(abs(bounds.x0) < 1e-6 and abs(bounds.y0) < 1e-6, "此 PDF 的显示页原点异常")
    need(isinstance(values, list) and len(values) == 4 and all(number(v) for v in values),
         "坐标由四个有限数值组成：左、上、右、下")
    x0, y0, x1, y1 = values
    need(0 <= x0 < x1 <= bounds.width and 0 <= y0 < y1 <= bounds.height,
         "裁框不能为空或超出显示页")
    return pdf.Rect(values)


def raster(pg, clip, dpi):
    ir = (clip * pdf.Matrix(dpi / 72, dpi / 72)).irect
    need(ir.width > 0 and ir.height > 0 and ir.width * ir.height <= MAX_PIXELS,
         "此框或预览超过 2400 万像素，请降低 DPI 或缩小裁框")
    image = pg.get_pixmap(clip=clip, dpi=dpi, colorspace=pdf.csRGB, alpha=False, annots=False)
    need(image.width > 0 and image.height > 0 and image.width * image.height <= MAX_PIXELS,
         "实际裁图尺寸超过上限")
    return image


def preview(paper, number, target, dpi=144):
    target = local(target, False)
    need(target.suffix.lower() == ".png" and dpi in PREVIEW_DPIS, "预览输出为 PNG；DPI 可选 72、144、216")
    source = read_bounded(paper, MAX_PAPER)
    with open_pdf(source) as doc:
        pg = page_at(doc, number)
        pix = raster(pg, pg.rect, dpi)
        write_new(target, pix.tobytes("png"))
        return {"schema":1,"paper_sha256":digest(source),"pdf_page":number,"rotation":pg.rotation,
                "coordinate_system":COORDINATES,"page_points":[pg.rect.width,pg.rect.height],
                "dpi":dpi,"pixels":[pix.width,pix.height],"pixel_origin":[pix.x,pix.y],
                "point_per_pixel":72/dpi,"preview":str(target)}


def requests(doc, spec, source):
    need(isinstance(spec, dict) and set(spec) == {"schema","paper_sha256","crops"} and
         type(spec["schema"]) is int and spec["schema"] == 1 and isinstance(spec["paper_sha256"],str)
         and SHA.fullmatch(spec["paper_sha256"]) and spec["paper_sha256"] == source,
         "清单版本不正确或原始 PDF SHA-256 不一致")
    jobs = spec["crops"]
    need(isinstance(jobs, list) and 1 <= len(jobs) <= 120, "每批须有 1–120 个裁图项")
    seen = set()
    for j in jobs:
        need(isinstance(j, dict) and set(j) in ({"file","panel","pdf_page","pdf_box"},
             {"file","panel","pdf_page","pdf_box","dpi"}), "裁图项字段不正确")
        file, panel = j["file"], j["panel"]
        need(isinstance(file,str) and ASSET.fullmatch(file) and file.casefold() not in seen,
             "裁图需使用独立的 assets/<ASCII 名称>.png，文件名不能重复")
        # Avoid platform-specific special filenames in a portable evidence directory.
        name = file.split("/")[-1].split(".")[0].upper()
        need(name not in {"CON","NUL","PRN","AUX",*(f"COM{i}" for i in range(1,10)),
                         *(f"LPT{i}" for i in range(1,10))}, "裁图名称是 Windows 保留名")
        seen.add(file.casefold())
        need(isinstance(panel,str) and 0 < len(panel) <= 120 and bool(panel.strip())
             and all(ord(ch) >= 32 for ch in panel), "须登记作者给出的图号或子面板号")
        pg = page_at(doc,j["pdf_page"])
        box = geometry(pg,j["pdf_box"])
        dpi = j.get("dpi",216)
        need(type(dpi) is int and dpi in CROP_DPIS, "裁图 DPI 可选 216、300、432、600、900")
        yield j, pg, box, dpi


def edge_review(pg, box, pix):
    """Signal possible boundary problems; the crop is never expanded or altered."""
    clipped = []
    seen = set()
    for word in pg.get_text("words"):
        # MuPDF words are unrotated, unlike the render clip and page.rect.
        rect = pdf.Rect(word[:4]) * pg.rotation_matrix
        overlap = rect & box
        if overlap.is_empty or min(overlap.width,overlap.height) < .45:
            continue
        if max(box.x0-rect.x0,box.y0-rect.y0,rect.x1-box.x1,rect.y1-box.y1) > .7:
            word = word[4][:40]
            if word not in seen:
                seen.add(word)
                clipped.append(word)
                if len(clipped) == 12:
                    break
    im = pix.samples_mv
    # Two non-white pixels are enough to flag borders/labels; purely white remains quiet.
    def occupied(samples):
        hits = 0
        for x, y in samples:
            q = y * pix.stride + 3*x
            if min(im[q],im[q+1],im[q+2]) < 232:
                hits += 1
                if hits == 2:
                    return True
        return False
    x, y = pix.width - 1, pix.height - 1
    grids = (((0,j) for j in range(pix.height)),((i,0) for i in range(pix.width)),
             ((x,j) for j in range(pix.height)),((i,y) for i in range(pix.width)))
    touching = [side for side,samples in zip(SIDE_NAMES,grids) if occupied(samples)]
    return {"touching_sides":touching,"clipped_pdf_words":clipped}


def build_batch(source_raw, spec_raw, on_file):
    source_hash = digest(source_raw)
    figures, warnings = [], []
    total = len(source_raw)
    with open_pdf(source_raw) as doc:
        ordered = list(requests(doc,json_read(spec_raw),source_hash))
        for j, pg, box, dpi in ordered:
            pix = raster(pg,box,dpi)
            need(min(pix.width,pix.height)>30,"裁图短边小于 31 像素，请核对边界或 DPI")
            data = pix.tobytes("png")
            total += len(data)
            need(len(data) <= MAX_IMAGE and total <= MAX_EXPANDED, "超出图序单图 12 MiB 或解包 64 MiB 限制")
            review = edge_review(pg,box,pix)
            if review["touching_sides"] or review["clipped_pdf_words"]:
                warnings.append(j["file"])
            on_file(j["file"],data)
            figures.append({"file":j["file"],"panel":j["panel"],"pdf_page":j["pdf_page"],
                            "pdf_box":j["pdf_box"],"dpi":dpi,"sha256":digest(data),
                            "size":[pix.width,pix.height],"pixel_origin":[pix.x,pix.y],
                            "page_rotation":pg.rotation,"edge_review":review})
    return {"schema":1,"status":"edge_review_required" if warnings else "pending_manual_review",
            "coordinate_system":COORDINATES,"render_engine":{"name":"PyMuPDF","version":pdf.__version__,
            "annotations":False},"paper":{"file":"paper.pdf","sha256":source_hash},
            "spec_sha256":digest(spec_raw),"figures":figures}


def crop(paper, plan, evidence):
    dst = local(evidence, False)
    source_raw = read_bounded(paper,MAX_PAPER)
    spec_raw = read_bounded(plan,MAX_SPEC)
    # Stage all outputs first: an invalid crop never becomes a partial evidence folder.
    with tempfile.TemporaryDirectory(prefix=".figureflow-crop-",dir=dst.parent) as tmp:
        stage = Path(tmp)/"evidence"
        (stage/"assets").mkdir(parents=True)
        record = build_batch(source_raw,spec_raw,lambda name,data:write_new(stage/name,data))
        write_new(stage/"paper.pdf",source_raw)
        write_new(stage/"crop-provenance.json",dump(record))
        need(not dst.exists() and not dst.is_symlink(),"另一个进程已经创建了输出目录")
        stage.rename(dst)
    return {"evidence_dir":str(dst),"status":record["status"],"figures":len(record["figures"]),
            "provenance":str(dst/"crop-provenance.json")}


def verify(paper, plan, evidence):
    dst = Path(evidence)
    need(dst.is_dir() and not dst.is_symlink(),"缺待核验裁图文件夹")
    source_raw = read_bounded(paper,MAX_PAPER)
    need(read_bounded(dst/"paper.pdf",MAX_PAPER)==source_raw,"证据目录中的 PDF 已变更")
    spec_raw = read_bounded(plan,MAX_SPEC)
    recorded = json_read(read_bounded(dst/"crop-provenance.json",4*1024**2))
    def compare(name,data):
        need(read_bounded(dst/name,MAX_IMAGE)==data,"原 PDF 复裁与本地原图不一致："+name)
    record = build_batch(source_raw,spec_raw,compare)
    need(recorded==record,"来源记录、批次或引擎版本与复裁不一致；请保留旧批次后重新核看")
    return {"status":record["status"],"figures":len(record["figures"]),"reproduced":True}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action",required=True)
    q = sub.add_parser("preview",help="渲染无边距原页；输出点数、像素尺寸和源文件 SHA-256")
    q.add_argument("paper",type=Path)
    q.add_argument("page",type=int)
    q.add_argument("out_png",type=Path)
    q.add_argument("--dpi",type=int,choices=PREVIEW_DPIS,default=144)
    for action in ("crop","verify"):
        q = sub.add_parser(action)
        for a in ("paper","crop_plan","evidence_dir"):
            q.add_argument(a,type=Path)
    a = p.parse_args()
    try:
        if a.action == "preview":
            result = preview(a.paper,a.page,a.out_png,a.dpi)
        elif a.action == "crop":
            result = crop(a.paper,a.crop_plan,a.evidence_dir)
        else:
            result = verify(a.paper,a.crop_plan,a.evidence_dir)
        print(dump(result).decode("utf-8"),end="")
    except (OSError,ValueError,OverflowError,RuntimeError,RecursionError) as err:
        p.exit(1,"精准裁图未完成："+str(err)+"\n")


if __name__ == "__main__":
    main()
