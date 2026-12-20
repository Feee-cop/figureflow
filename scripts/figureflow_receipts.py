"""Validate and preserve a PPT Master two-step artifact set as received.

These hashes check consistency, not authorship or authority. Only the local
operator can retrieve these raw bytes; never put them into result JSON.
"""
import hashlib
import io
import json
import re
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

FIRST = "confirm_ui/recommendations.stage1.json"
SECOND = "confirm_ui/recommendations.stage2.json"
SELECTION = "confirm_ui/template_selection.json"
RESULT = "confirm_ui/result.json"
SESSION = "confirm_ui/session.json"
BINDING = "pptmaster-order-contract.json"
NAMES = (FIRST, SECOND, SELECTION, RESULT, SESSION, BINDING)
NAME_SET = frozenset(NAMES)
MAX_FILE = 256 * 1024
MAX_TOTAL = 1024 * 1024

def need(ok, message):
    if not ok:
        raise ValueError(message)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def cannon(obj):
    return sha(json.dumps(obj, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), allow_nan=False).encode("utf-8"))

def _object(raw):
    need(0 < len(raw) <= MAX_FILE, "PPT Master 回执过大或为空")
    def unique(pairs):
        out = {}
        for k, v in pairs:
            need(k not in out, "PPT Master 回执存在重复 JSON 字段")
            out[k] = v
        return out
    def invalid_constant(_):
        raise ValueError("PPT Master 回执有无效 JSON 数值")
    try:
        obj = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique,
                         parse_constant=invalid_constant)
        need(isinstance(obj, dict), "PPT Master 回执须为 JSON 对象")
        # Reject malformed Unicode and excessively deep/unserializable objects.
        cannon(obj)
        return obj
    except (UnicodeError, json.JSONDecodeError, RecursionError, OverflowError) as e:
        raise ValueError("PPT Master 回执不能被读取为有效 JSON") from e

def from_zip(z, names, manifest, wire_manifest, paper_sha):
    present = NAME_SET.intersection(names)
    if not present:
        return {}
    need(present == NAME_SET, "PPT Master 两步原始回执缺文件，必须一并提交")
    sizes = [z.getinfo(k).file_size for k in NAMES]
    need(all(0 < s <= MAX_FILE for s in sizes) and sum(sizes) <= MAX_TOTAL,
         "PPT Master 回执大小超出限制")
    raw = {k: z.read(k) for k in NAMES}
    validate(raw, manifest, wire_manifest, paper_sha)
    return raw

def from_dir(directory, manifest, wire_manifest, paper_sha):
    directory = Path(directory).resolve(strict=True)
    raw = {}
    for name in NAMES:
        f = directory / name
        need(f.is_file() and not f.is_symlink() and f.resolve().is_relative_to(directory),
             "PPT Master 回执目录不完整或含目录外文件")
        with f.open("rb") as stream:
            raw[name] = stream.read(MAX_FILE + 1)
    validate(raw, manifest, wire_manifest, paper_sha)
    return raw

def packed(raw):
    body = io.BytesIO()
    with ZipFile(body, "w", compression=ZIP_DEFLATED) as z:
        for n in NAMES:
            z.writestr(ZipInfo(n, (2025, 1, 1, 0, 0, 0)), raw[n], compress_type=ZIP_DEFLATED)
    return body.getvalue()

def validate(raw, manifest, wire_manifest, paper_sha):
    need(set(raw) == NAME_SET and sum(len(v) for v in raw.values()) <= MAX_TOTAL,
         "PPT Master 回执不完整或超出总大小限制")
    a,b,s,r,session,bind = (_object(raw[x]) for x in NAMES)
    need(a.get("stage")=="stage1" and b.get("stage")=="stage2",
         "PPT Master 两步推荐记录不完整")
    need(type(s.get("schema_version")) is int and s["schema_version"]==1 and s.get("phase")=="template"
         and s.get("status")=="confirmed" and s.get("mode")=="free_design"
         and s.get("selections")==[] and s.get("root_snapshots")==[],
         "PPT Master 第一阶段须确认自由设计")
    options = s.get("options_sha256")
    need(isinstance(options,str) and re.fullmatch(r"[0-9a-f]{64}",options) is not None,
         "PPT Master 第一阶段的选项指纹无效")
    selection = cannon({k:s[k] for k in ("mode","selections","options_sha256","root_snapshots")})
    need(s.get("selection_sha256")==r.get("selection_sha256")==b.get("selection_sha256")==selection
         and r.get("stage1_sha256")==cannon(a), "PPT Master 两步回执不属于同一次会话")
    need(r.get("stage")=="final" and r.get("status")=="confirmed" and r.get("refine_spec") is False,
         "PPT Master 第二阶段没有最终确认")
    need(session.get("phase")=="strategist" and session.get("status")=="done"
         and session.get("current_stage")==session.get("result_stage")=="final"
         and session.get("recommendation_stage")=="stage2"
         and session.get("recommendation_file")==SECOND.rsplit("/",1)[1]
         and session.get("recommendation_version")==sha(raw[SECOND])
         and session.get("result_version")==sha(raw[RESULT])
         and session.get("template_selection_version")==sha(raw[SELECTION]),
         "PPT Master 已结束会话与推荐、选择或结果原件不符")
    page_text = str(r.get("page_count","")).strip().removesuffix("页").strip()
    need(re.fullmatch("[1-9][0-9]{0,2}",page_text) is not None and 1<=int(page_text)<=100,
         "PPT Master 最终回执未确认有效页数")
    pages = int(page_text)
    need(r.get("canvas")=="ppt169" and r.get("image_usage")==["provided"],
         "PPT Master 结果须采用 16:9 及提供的论文原图")
    need(type(bind.get("schema")) is int and type(bind.get("pages")) is int and
         bind=={"schema":1,"source":"PPT Master original confirm_ui","pages":pages,
                "paper_sha256":paper_sha,"manifest_sha256":sha(wire_manifest),
                "result_sha256":sha(raw[RESULT])}
         and type(manifest.get("page_count")) is int and manifest["page_count"]==pages,
         "PPT Master 确认与本单的论文、最终打包清单或页数不一致")
    public1={k:r.get(k,"") for k in ("audience","communication_intent","audience_outcome",
                                  "core_message","delivery_context","canvas","primary_language")}
    public1["template_mode"]="free_design"
    public2={"page_count":pages,"mode_behavior":r.get("mode_behavior") or r.get("mode",""),
             "visual_style_behavior":r.get("visual_style_behavior") or r.get("visual_style",""),
             "image_usage":r.get("image_usage"),"design_spec_depth":r.get("design_spec_depth")}
    public = manifest.get("design_contract")
    need(isinstance(public,dict) and type(public.get("schema")) is int
         and public=={"schema":1,"stage1":public1,"stage2":public2},
         "PPT Master 原始结果与发单使用的两步契约摘要不一致")

