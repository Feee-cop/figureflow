#!/usr/bin/env python3
"""Bind reviewed original-paper crops and source evidence into an upload manifest."""
import argparse
from pathlib import Path
import sys

from figureflow_client import (ASSET, MANIFEST_LIMIT, PAPER_LIMIT, IMAGE_LIMIT, check_image,
                               check_manifest, dumps, load_json, need, read_small, write_new)
from figureflow_evidence import verify_ledger
from figureflow_crop import verify as verify_crop_pixels
from figureflow_intake_contract import fingerprint, obj, tx, validate_meta
import io

def prepare(folder, ledger_file, reviews_file, title, pages, crop_plan):
    base=Path(folder).resolve()
    prov=load_json(read_small(base/"crop-provenance.json",MANIFEST_LIMIT))
    need(isinstance(prov,dict) and type(prov.get("schema")) is int and prov["schema"]==1
         and prov.get("status") in ("pending_manual_review","edge_review_required")
         and obj(prov.get("paper"),{"file","sha256"})
         and prov["paper"]["file"]=="paper.pdf"
         and isinstance(prov.get("figures"),list) and 1<=len(prov["figures"])<=120,
         "缺同版精准裁图的来源记录")
    paper=base/"paper.pdf"
    verify_crop_pixels(paper,crop_plan,base)
    raw=read_small(paper,PAPER_LIMIT)
    sha=fingerprint(raw)
    need(sha==prov["paper"]["sha256"],"原论文与裁图记录不匹配")
    rev=load_json(read_small(reviews_file,MANIFEST_LIMIT))
    need(obj(rev,{"schema","reviewer","figures"}) and type(rev["schema"]) is int and rev["schema"]==1
         and tx(rev["reviewer"],100) and isinstance(rev["figures"],list),
         "缺真实逐图核看记录；脚本不会填写通过")
    reviews={}
    for item in rev["figures"]:
        need(obj(item,{"file","status","note"}) and tx(item["file"],145)
             and bool(ASSET.fullmatch(item["file"])) and item["file"] not in reviews
             and item["status"]=="pass" and tx(item["note"],600),
             "待核、漏标、错页或重复图件不可提交")
        reviews[item["file"]]=item["note"]
    rows=[];figures=[]
    hashes={"paper.pdf":sha}
    for asset in prov["figures"]:
        need(isinstance(asset,dict) and all(k in asset for k in ("file","panel","pdf_page","pdf_box","dpi","sha256"))
             and isinstance(asset["file"],str) and bool(ASSET.fullmatch(asset["file"])), "裁图记录字段无效")
        name=asset["file"]
        need(name not in hashes and name in reviews,"图件重复或未通过逐图核验")
        path=base/name
        need(path.resolve().is_relative_to(base) and not path.is_symlink(),"拒绝目录外图件")
        data=read_small(path,IMAGE_LIMIT);hashes[name]=fingerprint(data)
        check_image(io.BytesIO(data),name)
        row={k:asset[k] for k in ("file","panel","pdf_page","pdf_box","dpi","sha256")}
        row.update(reviewer=rev["reviewer"],review_note=reviews[name])
        rows.append(row)
        figures.append({"file":name,"source":f'PDF 第 {asset["pdf_page"]} 页，{asset["panel"]}'})
    need(set(reviews)=={f["file"] for f in figures},"核看记录与裁切图件不一致")
    ledger=load_json(read_small(ledger_file,MANIFEST_LIMIT))
    validated=verify_ledger(paper,ledger,{x["file"] for x in figures})
    m=dict(schema=1,title=title,page_count=pages,figures=figures,
           intake=dict(schema=1,paper_sha256=sha,crops=rows,evidence=validated))
    check_manifest(m)
    validate_meta(m,hashes)
    output=dumps(m);need(len(output)<=MANIFEST_LIMIT,"取证清单过长；删去重复内容，不要截断关键出处")
    write_new(base/"manifest.json",output)
    return {"status":"ready_for_authorized_submission","figures":len(figures),"evidence_items":len(validated["items"]),"manifest":str(base/"manifest.json")}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("evidence_dir",type=Path)
    p.add_argument("ledger",type=Path)
    p.add_argument("crop_review",type=Path)
    p.add_argument("--crop-plan",required=True,type=Path)
    p.add_argument("--title",required=True)
    p.add_argument("--pages",required=True,type=int)
    a=p.parse_args()
    try:out=prepare(a.evidence_dir,a.ledger,a.crop_review,a.title,a.pages,a.crop_plan)
    except (ValueError,OSError,KeyError,TypeError) as exc:
        p.exit(1,f"取证未通过：{exc}\n")
    print(dumps(out).decode("utf-8"),end="")
if __name__=="__main__":main()
