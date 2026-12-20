"""Runs the unmodified PPT Master confirmation UI; never submits an order."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile

import figureflow_client as c

FIRST = "recommendations.stage1.json"
SECOND = "recommendations.stage2.json"
ORIGINAL = "paper.pdf"
BINDING = "pptmaster-order-contract.json"
SESSION = "contract-input.json"


def digest_json(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf8")).hexdigest()


def read(path):
    return c.load_json(c.read_small(path,1024*1024))


def recommendations(title,pages):
    return {"stage":"stage1","revision":secrets.token_hex(8),"lang":"zh","primary_language":"zh-CN",
      "recommend":{"canvas":"ppt169"},
      "template_options":{"schema_version":1,"phase":"template","lang":"zh","default_mode":"free_design","explicit_workspace_roots":[]},
      "audience":{"value":"科研组会与文献汇报"},
      "communication_intent":{"value":"汇报 "+title+"，归纳论文的研究问题、证据与结论"},
      "audience_outcome":{"value":"区分论文发现、研究范围和证据边界"},
      "core_message":{"value":"以原文图证为依据，不扩大因果或适用范围"},
      "delivery_context":{"value":f"文献汇报；暂建议 {pages} 页，在第二步确认确切页数"},
      "artifact_afterlife":{"value":"由排版方依据原文制作可编辑 PPTX"},
      "content_divergence":{"value":"仅使用提供的原论文和原图证据，非逐段翻译"}}


def second(sel,pages):
    settings=[
      ("evidence","蓝灰图证 · 证据递进","按研究问题、方法与证据顺序讲述；对照与限制紧贴相应原图。"),
      ("comparison","蓝灰图证 · 同口径对读","同口径比较放在一起，不同分析和分母拆组。"),
      ("question","蓝灰图证 · 问题领读","每页先聚焦一个研究问题，再用最贴切的原图证据支撑。")]
    dirs=[]
    for ident,title,flow in settings:
        dirs.append(dict(id=ident,name=title,note=flow,mode="custom",mode_behavior=flow,visual_style="custom",
          visual_style_behavior="图序排版方使用蓝灰底模和最新图文排版插件；客户不选择逐页版式。",
          icons="tabler-outline",
          color={"name":"蓝灰","palette":{"background":"#F8FBFE","secondary_bg":"#EFF5FB","primary":"#304674","accent":"#425D82","secondary_accent":"#7892C3","body_text":"#263650"}},
          typography={"name":"微软雅黑 + Arial","heading":{"primary":"Microsoft YaHei","english":"Arial","css":"sans-serif"},"body":{"primary":"Microsoft YaHei","english":"Arial","css":"sans-serif"},"body_size":24},
          image_strategy={"name":"论文原图","rendering":"custom","visual":"作者原始图证","mood":"清晰克制","behavior":"保留原文图的组名、坐标、单位、图例和标注。"}))
    return {"stage":"stage2","lang":"zh","selection_sha256":sel["selection_sha256"],
      "recommend":{"mode":"custom","visual_style":"custom","image_strategy":"custom","image_usage":["provided"],"generation_mode":"continuous"},
      "page_count":{"value":str(pages)},"image_notes":{"value":"仅使用经客户核验的论文原图。"},
      "proactive_speaker_notes":{"value":True},"proactive_custom_animations":{"value":False},
      "proactive_narration_audio":{"value":False},"refine_spec":{"value":False},
      "design_spec_depth":{"value":"brief"},"design_directions":{"selected":0,"candidates":dirs}}


def scope(selection):
    c.need(selection.get("status")=="confirmed" and selection.get("mode")=="free_design" and selection.get("selections")==[],
           "图序固定使用运营方底模；在 PPT Master 中请选择自由设计")


def validate_design_contract(manifest):
    data=manifest.get("design_contract")
    if data is None:
        return
    required={"schema","stage1","stage2"}
    if not isinstance(data,dict) or set(data)!=required or type(data["schema"]) is not int or data["schema"]!=1:
        raise ValueError("两步契约格式无效")
    a,b=data["stage1"],data["stage2"]
    af={"audience","communication_intent","audience_outcome","core_message","delivery_context","canvas","template_mode","primary_language"}
    bf={"page_count","mode_behavior","visual_style_behavior","image_usage","design_spec_depth"}
    if not isinstance(a,dict) or set(a)!=af or not isinstance(b,dict) or set(b)!=bf:
        raise ValueError("契约字段超出客户提交范围")
    for group,fields in ((a,af),(b,{"mode_behavior","visual_style_behavior","design_spec_depth"})):
        for field in fields:
            v=group[field]
            if not isinstance(v,str) or len(v)>1000:
                raise ValueError("契约文字类型不对或过长")
    if (a["canvas"]!="ppt169" or a["template_mode"]!="free_design" or b["image_usage"]!=["provided"]
        or type(b["page_count"]) is not int or b["page_count"]!=manifest.get("page_count")
        or b["design_spec_depth"] not in ("brief","complete")):
        raise ValueError("契约页数、画布、模板或图源与图序订单不符")

def public_contract(order,pages):
    r=read(Path(order)/"confirm_ui/result.json")
    a={k:r.get(k,"") for k in ("audience","communication_intent","audience_outcome","core_message","delivery_context","canvas","primary_language")}
    a["template_mode"]="free_design"
    b={"page_count":pages,"mode_behavior":r.get("mode_behavior") or r.get("mode",""),
       "visual_style_behavior":r.get("visual_style_behavior") or r.get("visual_style",""),
       "image_usage":r.get("image_usage"),"design_spec_depth":r.get("design_spec_depth")}
    public={"schema":1,"stage1":a,"stage2":b}
    validate_design_contract({"page_count":pages,"design_contract":public})
    return public


def validate_confirmations(order):
    d=Path(order)/"confirm_ui"
    r=read(d/"result.json")
    choose=read(d/"template_selection.json")
    a=read(d/FIRST); b=read(d/SECOND)
    scope(choose)
    c.need(r.get("stage")=="final" and r.get("status")=="confirmed" and r.get("refine_spec") is False,
           "必须完成 PPT Master 第二阶段最终确认；不允许以第一阶段或手写记录替代")
    c.need(choose.get("selection_sha256")==r.get("selection_sha256")==b.get("selection_sha256")
           and r.get("stage1_sha256")==digest_json(a),"两阶段回执不属于同一次 PPT Master 确认")
    c.need(r.get("canvas")=="ppt169" and r.get("image_usage")==["provided"],"图序订单要求 16:9，仅用提供的论文原图")
    requested=str(r.get("page_count","")).strip().removesuffix("页").strip()
    c.need(re.fullmatch("[1-9][0-9]{0,2}",requested) is not None and 1<=int(requested)<=100,
           "在 PPT Master 第二步填写单一整数页数（1–100），不要填写区间")
    return int(requested)


def verify_order_binding(order,manifest_bytes,paper_sha):
    d=Path(order)
    c.need((d/BINDING).is_file(),"请先运行客户侧 contract，完成 PPT Master 原版两步确认")
    b=read(d/BINDING)
    pages=validate_confirmations(d)
    m=c.load_json(manifest_bytes)
    c.need(b=={"schema":1,"source":"PPT Master original confirm_ui","pages":pages,
        "paper_sha256":paper_sha,"manifest_sha256":hashlib.sha256(manifest_bytes).hexdigest(),
        "result_sha256":c.file_sha(d/"confirm_ui/result.json")}
        and m["page_count"]==pages and m.get("design_contract")==public_contract(d,pages),"当前论文、页数或证据清单与原版确认回执不相符；未提交")


def atomic(path,raw):
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
            tmp=Path(f.name);f.write(raw)
        tmp.replace(path)
    finally:
        if tmp is not None and tmp.exists():
            tmp.unlink()


def finish_contract(evidence,order):
    root=Path(evidence); order=Path(order)
    p=root/"manifest.json"
    raw=c.read_small(p,c.MANIFEST_LIMIT);m=c.load_json(raw);c.check_manifest(m)
    paper_sha=c.file_sha(root/ORIGINAL)
    initial=read(order/SESSION)
    c.need(initial=={"paper_sha256":paper_sha,"manifest_sha256":hashlib.sha256(raw).hexdigest()},
           "确认期间材料发生变化；请为新材料重新走两步确认")
    pages=validate_confirmations(order)
    m["page_count"]=pages
    m["design_contract"]=public_contract(order,pages)
    raw=c.dumps(m)
    atomic(p,raw)
    c.write_new(order/BINDING,c.dumps({"schema":1,"source":"PPT Master original confirm_ui","pages":pages,
       "paper_sha256":paper_sha,"manifest_sha256":hashlib.sha256(raw).hexdigest(),
       "result_sha256":c.file_sha(order/"confirm_ui/result.json")}))
    verify_order_binding(order,raw,paper_sha)
    print(f"PPT Master 两步已确认：{pages} 页。未上传、未占用额度。",flush=True)
    return pages


def contract(evidence,order,no_browser=False,wait_seconds=590):
    evidence,order=Path(evidence).resolve(),Path(order).resolve()
    c.need(evidence!=order,"证据与订单目录须分开")
    c.need(not any((order/x).exists() for x in ("submission.zip","order.json")),
           "订单已启动；按原回执续查，不要重做确认")
    raw=c.read_small(evidence/"manifest.json",c.MANIFEST_LIMIT)
    m=c.load_json(raw);c.check_manifest(m)
    sha=c.file_sha(evidence/ORIGINAL)
    order.mkdir(parents=True,exist_ok=True)
    if (order/BINDING).exists():
        verify_order_binding(order,raw,sha);return
    inp={"paper_sha256":sha,"manifest_sha256":hashlib.sha256(raw).hexdigest()}
    if (order/SESSION).exists():
        c.need(read(order/SESSION)==inp,"材料已改变；请用新目录重新确认")
    else:
        c.write_new(order/SESSION,c.dumps(inp))
    d=order/"confirm_ui";d.mkdir(exist_ok=True)
    if not (d/FIRST).exists():
        c.write_new(d/FIRST,c.dumps(recommendations(m["title"],m["page_count"])))
    vendor=Path(__file__).resolve().parents[1]/"vendor/ppt-master/scripts/confirm_ui/server.py"
    c.need(vendor.is_file(),"ZIP 不完整：缺少原版 PPT Master")
    env=dict(os.environ);env.pop("FIGUREFLOW_KEY",None);env.pop("FIGUREFLOW_URL",None)
    def run(*args):
        subprocess.run([sys.executable,"-B",str(vendor),str(order),*args],check=True,env=env)
    if (d/"result.json").exists() and read(d/"result.json").get("stage")=="final":
        finish_contract(evidence,order);return
    run("--daemon",*(["--no-browser"] if no_browser else []))
    print("请在原版 PPT Master 页面确认第一步方向，并在第二步填写确切页数、点击确认最终方案。",flush=True)
    run("--wait-only","--wait-stage","stage1","--wait-timeout",str(wait_seconds))
    r=read(d/"result.json"); sel=read(d/"template_selection.json");scope(sel)
    c.need(r.get("stage")=="stage1" and r.get("status")=="stage1-confirmed" and r.get("canvas")=="ppt169"
           and r.get("selection_sha256")==sel.get("selection_sha256"),"第一步须确认 16:9 自由设计")
    if not (d/SECOND).exists():
        atomic(d/SECOND,c.dumps(second(sel,m["page_count"])))
    run("--wait-only","--wait-stage","final","--wait-timeout",str(wait_seconds))
    finish_contract(evidence,order)
    run("--shutdown")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence",type=Path);parser.add_argument("order",type=Path)
    parser.add_argument("--no-browser",action="store_true")
    parser.add_argument("--wait-seconds",type=int,default=590)
    a=parser.parse_args()
    try:
        c.need(1<=a.wait_seconds<=590,"等待秒数须为 1–590")
        contract(a.evidence,a.order,a.no_browser,a.wait_seconds)
    except (OSError,ValueError,subprocess.CalledProcessError) as e:
        parser.exit(1,str(e)+chr(10))


if __name__=="__main__":
    main()
