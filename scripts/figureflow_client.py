#!/usr/bin/env python3
"""Submit FigureFlow evidence and assemble an editable PowerPoint on this computer."""
import argparse
import figureflow_receipts as confirmations
import hashlib
import ipaddress
import io
import json
import math
import os
from pathlib import Path
import re
import secrets
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import (HTTPRedirectHandler, ProxyHandler, Request, build_opener)
import zipfile
from figureflow_intake_contract import validate_meta, fingerprint

from figureflow_result_v2 import decode_result, MAX_RESULT_V2

MIB = 1024**2
LIMIT = 48 * MIB
EXPANDED = 64 * MIB
PAPER_LIMIT = 35 * MIB
IMAGE_LIMIT = 12 * MIB
JSON_LIMIT = 2 * MIB
MANIFEST_LIMIT = 128 * 1024
ASSET = re.compile(r"assets/[a-zA-Z0-9][a-zA-Z0-9_.-]{0,119}\.(?:png|jpe?g)")
TOKEN = re.compile(r"[a-zA-Z0-9_-]{1,128}")
IDEM = re.compile(r"[a-zA-Z0-9._:-]{8,128}")
COLOR = re.compile(r"[0-9a-fA-F]{6}")


def need(condition, message):
    if not condition:
        raise ValueError(message)


def load_json(raw):
    def reject_constant(value):
        raise ValueError("JSON 内不支持 NaN 或 Infinity")
    def no_duplicates(pairs):
        out = {}
        for key, value in pairs:
            need(key not in out, "JSON 内字段重复")
            out[key] = value
        return out
    return json.loads(raw.decode("utf-8-sig"), parse_constant=reject_constant,
                      object_pairs_hook=no_duplicates)


def dumps(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")


def read_small(path, limit):
    with Path(path).open("rb") as f:
        data = f.read(limit + 1)
    need(len(data) <= limit, "文件超出大小限制")
    return data


def check_manifest(manifest):
    need(isinstance(manifest, dict) and {"schema", "title", "page_count", "figures"} <= set(manifest) <= {"schema", "title", "page_count", "figures", "intake", "design_contract"}
         and type(manifest["schema"]) is int and manifest["schema"] == 1, "manifest 格式不正确")
    need(isinstance(manifest["title"], str) and bool(manifest["title"].strip()) and len(manifest["title"]) <= 200,
         "请填 1–200 字的标题")
    need(type(manifest["page_count"]) is int and 1 <= manifest["page_count"] <= 100,
         "目标幻灯片页数需为 1–100 的整数")
    figs = manifest["figures"]
    need(isinstance(figs, list) and 1 <= len(figs) <= 120, "至少登记一张真实原图")
    names = set()
    for item in figs:
        need(isinstance(item, dict) and set(item) == {"file", "source"} and
             isinstance(item["file"], str) and bool(ASSET.fullmatch(item["file"])) and
             isinstance(item["source"], str) and bool(item["source"].strip()) and len(item["source"]) <= 500,
             "图件路径须为 assets/<ASCII文件名>.png/.jpg/.jpeg，并填写出处")
        need(item["file"].lower() not in names, "图件名重复")
        names.add(item["file"].lower())
    validate_meta(manifest)
    return [item["file"] for item in figs]


def check_image(f, name):
    from PIL import Image
    with Image.open(f, formats=("PNG", "JPEG")) as im:
        want = "PNG" if name.endswith(".png") else "JPEG"
        need(im.format == want and im.width > 0 and im.height > 0 and
             im.width * im.height <= 24_000_000 and getattr(im, "n_frames", 1) == 1,
             "图像格式、帧数或像素数不符合要求")
        size = im.size
        im.verify()
        return size


def check_pdf(p):
    need(p[:5] == b"%PDF-", "paper.pdf 不是有效的 PDF 文件")


def inspect_bundle(raw, decode_images=False):
    need(len(raw) <= LIMIT, "ZIP 超出本机大小限制")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        rows = z.infolist()
        need(len(rows) <= 122 + len(confirmations.NAMES) and all(not x.is_dir() and not x.flag_bits & 1 and
             x.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) and
             ((x.external_attr >> 16) & 0xF000) != 0xA000 for x in rows), "ZIP 含不支持的条目")
        names = [x.filename for x in rows]
        need(len(names) == len({p.lower() for p in names}) and
             sum(x.file_size for x in rows) <= EXPANDED, "ZIP 含重复文件或解压后过大")
        need("manifest.json" in names and "paper.pdf" in names and
             z.getinfo("manifest.json").file_size <= MANIFEST_LIMIT, "ZIP 缺少有效材料清单或论文")
        mf = z.read("manifest.json")
        manifest = load_json(mf)
        assets = check_manifest(manifest)
        extra = set(names) - {"manifest.json", "paper.pdf", *assets}
        need(not extra or extra == confirmations.NAME_SET, "ZIP 与清单或 PPT Master 回执文件不一致")
        if extra:
            confirmations.from_zip(z, names, manifest, mf, confirmations.sha(z.read("paper.pdf")))
        need(z.getinfo("paper.pdf").file_size <= PAPER_LIMIT and
             all(z.getinfo(name).file_size <= IMAGE_LIMIT for name in assets), "PDF或图件超出大小限制")
        with z.open("paper.pdf") as f:
            check_pdf(f.read(5))
        if decode_images or "intake" in manifest:
            fixed={"paper.pdf":fingerprint(z.read("paper.pdf"))} if "intake" in manifest else {}
            for name in assets:
                data=z.read(name)
                if decode_images: check_image(io.BytesIO(data), name)
                if "intake" in manifest: fixed[name]=fingerprint(data)
            if "intake" in manifest: validate_meta(manifest,fixed)
    return manifest


def write_new(path, data):
    with Path(path).open("xb") as f:
        f.write(data)


def pack(workdir, output, contract_dir=None):
    base = Path(workdir).resolve()
    mf = read_small(base / "manifest.json", MANIFEST_LIMIT)
    manifest = load_json(mf)
    assets = check_manifest(manifest)
    total = len(mf)
    buf = io.BytesIO()
    fixed={}
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", mf)
        for name in ("paper.pdf", *assets):
            path = base / name
            need(path.resolve().is_relative_to(base) and not path.is_symlink(), "不得引用目录外文件")
            data = read_small(path, min(EXPANDED - total, PAPER_LIMIT if name == 'paper.pdf' else IMAGE_LIMIT))
            total += len(data)
            if name == "paper.pdf":
                check_pdf(data)
                paper_sha = confirmations.sha(data)
            else:
                check_image(io.BytesIO(data), name)
            z.writestr(name, data)
            if "intake" in manifest: fixed[name]=fingerprint(data)
        if contract_dir is not None:
            records = confirmations.from_dir(contract_dir, manifest, mf, paper_sha)
            need(total + sum(map(len, records.values())) <= EXPANDED, "含回执的材料超出解压大小限制")
            for name in confirmations.NAMES:
                z.writestr(name, records[name])
    if "intake" in manifest: validate_meta(manifest,fixed)
    need(buf.tell() <= LIMIT, "ZIP 超出本机大小限制")
    write_new(output, buf.getbuffer())
    return {"bundle": str(output), "page_count": manifest["page_count"], "figures": len(assets)}


def endpoint(base):
    u = urlsplit(base)
    need(u.scheme in {"http", "https"} and u.hostname and not u.username and not u.password and
         not u.query and not u.fragment and u.path in ("", "/"), "服务地址必须是 HTTP(S) 根地址")
    if u.scheme == "http":
        try:
            local = ipaddress.ip_address(u.hostname).is_loopback
        except ValueError:
            local = u.hostname.lower() == "localhost"
        need(local, "仅允许使用 HTTP 连接本机，远程必须使用 HTTPS")
    return base.rstrip("/"), u.scheme == "http"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request(base, path, payload=None, idem=None, *, timeout=60):
    origin, local = endpoint(base)
    key = os.getenv("FIGUREFLOW_KEY", "").strip()
    need(bool(TOKEN.fullmatch(key)), "请通过环境变量 FIGUREFLOW_KEY 提供有效密钥；没有密钥请访问图序官网 https://figureflow.fig-svg.top/ 获取密钥")
    headers = {"Authorization": "Bearer " + key, "Accept": "application/json",
               "User-Agent": "FigureFlow-Client/1.6"}
    if payload is not None:
        headers.update({"Content-Type": "application/zip", "Idempotency-Key": idem})
    opener = build_opener(NoRedirect(), *([ProxyHandler({})] if local else []))
    try:
        with opener.open(Request(origin + path, payload, headers), timeout=timeout) as res:
            cap = MAX_RESULT_V2 if path.endswith("/layout") else JSON_LIMIT
            body = res.read(cap + 1)
        need(len(body) <= cap, "服务器响应超出大小限制")
        return load_json(body)
    except HTTPError as err:
        # Do not print a server response that could echo a credential or malicious content.
        hints = {
            401: "密钥未发放或无效，请访问图序官网 https://figureflow.fig-svg.top/ 获取或核对密钥",
            402: "可用额度不足，请前往图序官网 https://figureflow.fig-svg.top/ 充值；到账后重新查询额度",
            403: "访问请求被拒绝。请确认公网地址，若仍失败只需向客服提供错误码和 Ray ID。",
            404: "任务不存在或当前密钥无权读取",
            413: "上传 ZIP 不得超过 48 MiB",
            422: "服务器未接受材料，请检查 PDF、清单和图件",
        }
        if err.code == 409:
            info = "任务尚未交付" if path.endswith("/layout") else "提交编号与服务器记录冲突"
        else:
            info = hints.get(err.code, "提交状态不明时用同一回执和 ZIP 查询／重试")
        ray = (err.headers.get("CF-Ray") or "").strip() if err.headers else ""
        trace = f"（Ray ID: {ray}）" if err.code == 403 and re.fullmatch(r"[0-9a-fA-F]{12,32}(?:-[A-Z]{3})?", ray) else ""
        raise ValueError(f"服务返回 HTTP {err.code}：{info}{trace}") from None
    except (TimeoutError, URLError, ConnectionError):
        raise ValueError("连接失败或超时；提交状态不明时务必保留原 ZIP 和原回执重试") from None


def checked_id(value):
    need(isinstance(value, str) and TOKEN.fullmatch(value), "任务编号不合法")
    return value


def save_receipt(path, data):
    path = Path(path)
    temp = path.with_name(path.name + "." + secrets.token_hex(6) + ".tmp")
    try:
        write_new(temp, dumps(data))
        temp.replace(path)
    finally:
        if temp.exists():
            temp.unlink()


def get_receipt(path):
    r = load_json(read_small(path, 32 * 1024))
    need(isinstance(r, dict) and r.get("schema") == 1 and isinstance(r.get("endpoint"), str) and
         isinstance(r.get("sha256"), str) and re.fullmatch(r"[0-9a-f]{64}", r["sha256"]) and
         isinstance(r.get("idempotency_key"), str) and IDEM.fullmatch(r["idempotency_key"]),
         "任务回执损坏")
    return r


def submit(base, bundle, receipt, idem=None):
    base, _ = endpoint(base)
    raw = read_small(bundle, LIMIT)
    inspect_bundle(raw)
    fingerprint = hashlib.sha256(raw).hexdigest()
    receipt = Path(receipt)
    if receipt.exists():
        record = get_receipt(receipt)
        need(record["endpoint"] == base and record["sha256"] == fingerprint,
             "服务地址或 ZIP 指纹与原回执不符，不会作为同一订单重试")
        need(idem is None or idem == record["idempotency_key"], "不能替换原回执的幂等键")
        if record.get("job_id"):
            response = request(base, "/api/v1/jobs/" + checked_id(record["job_id"]))
            need(isinstance(response, dict), "任务响应格式不正确")
            response.setdefault("job_id", record["job_id"])
            return response
    else:
        idem = idem or secrets.token_hex(24)
        need(IDEM.fullmatch(idem), "幂等键为 8–128 位 ASCII 字母、数字、点、下划线、短横线或冒号")
        record = {"schema": 1, "endpoint": base, "sha256": fingerprint, "idempotency_key": idem}
        # Store before posting so an interrupted first attempt is still safely retryable.
        write_new(receipt, dumps(record))
    response = request(base, "/api/v1/jobs", raw, record["idempotency_key"])
    need(isinstance(response, dict), "提交响应格式不正确")
    record["job_id"] = checked_id(response.get("job_id") or response.get("id"))
    save_receipt(receipt, record)
    return response


def get_job(base, receipt, layout=False, *, timeout=60):
    base, _ = endpoint(base)
    record = get_receipt(receipt)
    need(record["endpoint"] == base, "服务地址与任务回执不一致")
    return request(base, "/api/v1/jobs/" + checked_id(record.get("job_id")) + ("/layout" if layout else ""), timeout=timeout)


def verify_scene(obj, manifest, jobid):
    need(isinstance(obj, dict) and set(obj) == {"schema", "job_id", "slides"} and type(obj.get("schema")) is int and obj["schema"] == 1 and
         obj.get("job_id") == jobid, "排版结果的版本或任务编号不匹配")
    slides = obj.get("slides")
    need(isinstance(slides, list) and len(slides) == manifest["page_count"],
         "结果页数和提交页数不一致")
    assets = {i["file"] for i in manifest["figures"]}
    def color(v):
        return isinstance(v, str) and bool(COLOR.fullmatch(v))
    def num(v):
        return type(v) in (int, float) and abs(v) <= 500 and math.isfinite(v)
    count = 0
    image_count = 0
    for slide in slides:
        need(isinstance(slide, dict) and set(slide) == {"background", "elements"}, "无效的幻灯片")
        elems = slide.get("elements")
        need(color(slide.get("background")) and isinstance(elems, list) and 1 <= len(elems) <= 150,
             "画布背景或元素不合法")
        need(any(isinstance(e,dict) and e.get("type") in ("text","image") for e in elems),
             "纯装饰页不可以交付")
        count += len(elems)
        need(count <= 5000, "布局元素超过上限")
        for e in elems:
            need(isinstance(e, dict), "无效的排版元素")
            box = e.get("box")
            need(isinstance(box, list) and len(box) == 4 and all(num(v) and 0 <= v <= 1 for v in box)
                 and box[2] > 0 and box[3] > 0 and box[0] + box[2] <= 1.000001 and
                 box[1] + box[3] <= 1.000001, "排版元素越出画布")
            kind = e.get("type")
            if kind == "text":
                t = e.get("text")
                need(set(e) == {"type", "box", "text", "pt", "color", "bold"} and
                     isinstance(t, str) and bool(t.strip()) and len(t) <= 2500 and
                     all(c in "\n\t\r" or ord(c) >= 32 for c in t) and
                     color(e.get("color")) and num(e.get("pt")) and 8 <= e["pt"] <= 100 and
                     type(e.get("bold")) is bool, "文字、字号或颜色不合法")
            elif kind == "rect":
                need(set(e) == {"type","box","color"} and color(e.get("color")), "矩形颜色不合法")
            elif kind == "image":
                need(set(e) == {"type","box","file"} and isinstance(e.get("file"), str) and
                     e["file"] in assets, "图件并非提交的原始证据图")
                image_count += 1
            else:
                raise ValueError("未知元素类型")
    need(image_count > 0, "排版结果没有使用提交的原图")


def verify_result(scene, manifest, job_id):
    if isinstance(scene,dict) and scene.get("schema")==2:
        return decode_result(scene,job_id,manifest["page_count"])
    verify_scene(scene,manifest,job_id)
    return None

def assemble(bundle, layout, receipt, output):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_AUTO_SIZE
    from pptx.oxml.xmlchemy import OxmlElement
    from pptx.oxml.ns import qn
    from pptx.util import Inches, Pt
    raw = read_small(bundle, LIMIT)
    record = get_receipt(receipt)
    need(hashlib.sha256(raw).hexdigest() == record["sha256"], "回执与原 ZIP 指纹不一致")
    manifest = inspect_bundle(raw)
    scene = load_json(read_small(layout, MAX_RESULT_V2))
    native = verify_result(scene, manifest, checked_id(record.get("job_id")))
    if native is not None:
        write_new(output,native)
        return {"pptx":str(output),"slides":manifest["page_count"],"job_id":record["job_id"]}
    prs = Presentation()
    prs.slide_width = 12192000
    prs.slide_height = 6858000
    rgb = lambda s: RGBColor.from_string(s.upper())
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for s in scene["slides"]:
            slide = prs.slides.add_slide(prs.slide_layouts[6])
            slide.background.fill.solid()
            slide.background.fill.fore_color.rgb = rgb(s["background"])
            for e in s["elements"]:
                x, y, w, h = [round(v * size) for v, size in zip(e["box"], [prs.slide_width, prs.slide_height] * 2)]
                w, h = min(w, prs.slide_width - x), min(h, prs.slide_height - y)
                need(w > 0 and h > 0, "元素尺寸低于 PowerPoint 最小尺寸")
                if e["type"] == "image":
                    image = io.BytesIO(z.read(e["file"]))
                    iw, ih = check_image(image, e["file"])
                    image.seek(0)
                    # Contain, never stretch or implicitly crop evidence.
                    fit = min(w / iw, h / ih)
                    dw, dh = max(1, round(iw * fit)), max(1, round(ih * fit))
                    slide.shapes.add_picture(image, x + (w - dw)//2, y + (h - dh)//2, dw, dh)
                elif e["type"] == "rect":
                    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, x, y, w, h)
                    style = shape._element.find(qn("p:style"))
                    if style is not None:
                        shape._element.remove(style)
                    shape.fill.solid()
                    shape.fill.fore_color.rgb = rgb(e["color"])
                    shape.line.fill.background()
                else:
                    box = slide.shapes.add_textbox(x, y, w, h)
                    tf = box.text_frame
                    tf.clear()
                    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = Inches(0)
                    tf.word_wrap = True
                    tf.auto_size = MSO_AUTO_SIZE.NONE
                    for n, line in enumerate(e["text"].replace("\r\n", "\n").replace("\r", "\n").split("\n")):
                        p = tf.paragraphs[0] if n == 0 else tf.add_paragraph()
                        p.space_before = p.space_after = Pt(0)
                        run = p.add_run()
                        run.text = line
                        run.font.name = "Arial"
                        ea = OxmlElement("a:ea")
                        ea.set("typeface", "Microsoft YaHei")
                        run._r.get_or_add_rPr().append(ea)
                        run.font.size = Pt(e["pt"])
                        run.font.bold = e["bold"]
                        run.font.color.rgb = rgb(e["color"])
    buffer = io.BytesIO()
    prs.save(buffer)
    write_new(output, buffer.getbuffer())
    return {"pptx": str(output), "slides": len(prs.slides), "job_id": record["job_id"]}


def file_sha(path):
    with Path(path).open("rb") as f:
        sha = hashlib.sha256()
        for chunk in iter(lambda: f.read(1024**2), b""):
            sha.update(chunk)
        return sha.hexdigest()


def download_layout(base, bundle, receipt, layout):
    record = get_receipt(receipt)
    raw = read_small(bundle, LIMIT)
    need(hashlib.sha256(raw).hexdigest() == record["sha256"], "回执与原 ZIP 指纹不一致")
    manifest = inspect_bundle(raw)
    scene = get_job(base, receipt, layout=True)
    verify_result(scene, manifest, checked_id(record.get("job_id")))
    body = json.dumps(scene, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    if layout.exists():
        need(load_json(read_small(layout, LIMIT)) == scene,
             "本地排版与服务端结果不一致；请保留订单并将该文件另存后续查")
    else:
        write_new(layout, body)
    return {"layout": str(layout), "job_id": record["job_id"]}


def credit_units(value):
    need(type(value) is int and value >= 0, "服务端未返回可核对的额度")
    return f"{value // 100}.{value % 100:02d}"


def account_credits(base):
    data = request(base, "/api/v1/balance")
    return {"available_credits": credit_units(data.get("available_cents")),
            "held_credits": credit_units(data.get("held_cents")),
            "balance_credits": credit_units(data.get("balance_cents"))}


def delivery_credits(base, status):
    need(status.get("state") == "ready", "订单尚未交付，不能报为已扣除")
    used = credit_units(status.get("cost_cents"))
    return {"used_credits": used, "available_credits": account_credits(base)["available_credits"]}


def display_status(status):
    data = dict(status)
    if "cost_cents" in data:
        field = "used_credits" if data.get("state") == "ready" else "order_credits"
        data[field] = credit_units(data.pop("cost_cents"))
    return data


def workflow(base, evidence, workspace, wait_seconds=0, authorized_submit=False):
    """One persistent order per work directory; polling never creates a new order."""
    base, _ = endpoint(base)
    need(type(wait_seconds) is int and 0 <= wait_seconds <= 300, "等待秒数必须在 0–300 之间")
    # Before accepting paid work, verify this Python environment can produce the artifact.
    try:
        import PIL, pptx
    except ImportError:
        raise ValueError("请先在本机安装客户端 requirements.txt 中的依赖") from None
    work = Path(workspace)
    bundle, receipt, layout, output, done = [work / f for f in (
        "submission.zip", "order.json", "layout.json", "output.pptx", "completed.json")]
    record = get_receipt(receipt) if receipt.exists() else None
    if not record or not record.get("job_id"):
        need(authorized_submit, "未授权发起提交；用户同意上传和预占额度后才加 --authorized-submit")
    if record:
        need(record["endpoint"] == base, "服务地址与任务回执不一致")
        need(bundle.is_file() and file_sha(bundle) == record["sha256"],
             "订单工作目录的原 ZIP 缺失或已修改；请恢复原件，不要新建订单")
    need(not (layout.exists() or output.exists() or done.exists()) or
         (record and record.get("job_id")), "工作目录含其他订单产物；请找回原订单回执")
    if not record or not record.get("job_id"):
        if bundle.exists():
            with zipfile.ZipFile(bundle) as z:
                manifest_bytes = z.read("manifest.json")
                original_pdf_sha = hashlib.sha256(z.read("paper.pdf")).hexdigest()
        else:
            manifest_bytes = read_small(Path(evidence)/"manifest.json", MANIFEST_LIMIT)
            original_pdf_sha = file_sha(Path(evidence)/"paper.pdf")
        manifest = load_json(manifest_bytes)
        check_manifest(manifest)
        from figureflow_pptmaster_contract import verify_order_binding
        verify_order_binding(work,manifest_bytes,original_pdf_sha)
    work.mkdir(parents=True, exist_ok=True)
    if not bundle.exists():
        pack(evidence, bundle, contract_dir=work)
    if done.exists():
        marker = load_json(read_small(done, 32 * 1024))
        need(isinstance(marker, dict) and marker.get("job_id") == record["job_id"] and
             marker.get("bundle_sha256") == record["sha256"] and layout.is_file() and output.is_file() and
             marker.get("layout_sha256") == file_sha(layout) and
             marker.get("pptx_sha256") == file_sha(output),
             "已完成的文件发生变化；保留 order.json 和 submission.zip，不要用本机布局替代服务端成品")
        credits = marker.get("credits_at_delivery")
        if credits is None:
            credits = delivery_credits(base, get_job(base, receipt))
        return {"state":"ready", "job_id":record["job_id"], "pptx":str(output),
                "layout":str(layout), "slides":marker["slides"], "resumed":True,
                "credits_at_delivery":credits}
    need(not output.exists(), "发现没有完成回执的 PPTX；请先检查并移出该 PPTX，再用同一目录继续")
    if record and record.get("job_id"):
        status = get_job(base, receipt)
    else:
        status = submit(base, bundle, receipt)
    record = get_receipt(receipt)
    deadline = time.monotonic() + wait_seconds
    while True:
        state = status.get("state") if isinstance(status, dict) else None
        need(state in {"queued", "working", "ready", "failed"}, "服务返回未知任务状态；保留回执查询")
        if state == "ready":
            break
        seconds = deadline - time.monotonic()
        if state == "failed" or seconds <= 1:
            return {"state":state, "job_id":record["job_id"], "receipt":str(receipt),
                    "message":"任务未交付，未生成 PPTX；可查询此任务，不要重建订单"}
        time.sleep(min(3, seconds - 0.5))
        status = get_job(base, receipt, timeout=max(0.1,min(10,deadline-time.monotonic())))
    credits = delivery_credits(base, status)
    download_layout(base, bundle, receipt, layout)
    result = assemble(bundle, layout, receipt, output)
    write_new(done, dumps({"job_id":result["job_id"],"slides":result["slides"],"bundle_sha256":record["sha256"],
                           "layout_sha256":file_sha(layout),"pptx_sha256":file_sha(output), "credits_at_delivery":credits}))
    return {"state":"ready", "layout":str(layout), "credits_at_delivery":credits, **result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", default=os.getenv("FIGUREFLOW_URL", "https://figureflow.fig-svg.top"))
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("balance")
    p = sub.add_parser("status")
    p.add_argument("receipt", type=Path)
    p = sub.add_parser("workflow", help="打包、提交/续查、取回布局并本机组装")
    p.add_argument("evidence", type=Path)
    p.add_argument("workspace", type=Path)
    p.add_argument("--authorized-submit", action="store_true", help="用户已授权提交材料和预占相应额度")
    p.add_argument("--wait-seconds", type=int, default=0, help="最多额外轮询 0–300 秒（默认不等待）")
    a = parser.parse_args()
    try:
        if a.command == "balance":
            result = account_credits(a.endpoint)
        elif a.command == "status":
            result = display_status(get_job(a.endpoint, a.receipt))
        else:
            result = workflow(a.endpoint, a.evidence, a.workspace, a.wait_seconds, a.authorized_submit)
        print(dumps(result).decode("utf-8"), end="")
    except (ValueError, OSError, OverflowError, RecursionError, zipfile.BadZipFile) as e:
        parser.exit(1, "未完成：" + str(e) + "\n")


if __name__ == "__main__":
    main()
