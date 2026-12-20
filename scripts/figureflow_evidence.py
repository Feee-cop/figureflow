"""Local FigureFlow evidence intake. No network, cropping, or slide decisions.

Inspect prints the actual selectable PDF text in blocks with PDF-point boxes.
Validate checks literal text on one-based physical pages, not the printed page
number. It does not certify that a figure supports a claim or that optional
transcriptions match the visible axes. Inspect both the PDF and crop manually.
No values, comparison groups, doses, dates or sample sizes are guessed.
"""
import argparse
import json
import re
import sys
from pathlib import Path

import pymupdf

PDF_MAX = 35 * 1024 * 1024
LEDGER_MAX = 256 * 1024
KINDS = {"method", "figure", "result", "background", "discussion"}
REQUIRED = {"id", "kind", "pdf_page", "source_fragment"}
ID = re.compile(r"[A-Za-z][A-Za-z0-9._-]{0,39}", re.ASCII)
ASSET = re.compile(r"assets/[A-Za-z0-9][A-Za-z0-9_.-]{0,119}\.(?:png|jpg|jpeg)", re.ASCII)
OPTIONAL = dict(figure=160, panel=120, crop=145, measure=250, comparison=500,
                value=300, unit=80, sample_context=350, condition=350,
                locator=220, uncertainty=450)
ITEM_ORDER = ("id", "kind", "pdf_page", "source_fragment", *OPTIONAL)


def _text(x, upper):
    return (isinstance(x, str) and bool(x.strip()) and len(x) <= upper
            and not any(ord(ch) < 32 and ch not in "\n\r\t" for ch in x))


def _norm(x):
    # Only whitespace changes. Case, symbols, punctuation and signs must match.
    return " ".join(x.split())


def _pdf(paper):
    # Also accept bytes for a caller that already holds the ZIP member in memory.
    try:
        if not isinstance(paper, bytes):
            paper = Path(paper)
            if paper.stat().st_size > PDF_MAX:
                raise ValueError("原文 PDF 超过 35 MiB")
            paper = paper.read_bytes()
        if not (0 < len(paper) <= PDF_MAX and paper.startswith(b"%PDF-")):
            raise ValueError("提供完整的本地 PDF（不超过 35 MiB）")
        d = pymupdf.open(stream=paper, filetype="pdf")
        if d.needs_pass or not d.page_count:
            d.close()
            raise ValueError("PDF 需要口令或不可读取；请在本机提供可读版本")
        return d
    except (OSError, RuntimeError) as e:
        raise ValueError("无法读取论文 PDF") from e


def _blocks(page):
    # (x0,y0,x1,y1,text,block_id,block_type) in PDF point units. No OCR guessing.
    return [b for b in page.get_text("blocks", sort=True) if b[6] == 0 and b[4].strip()]


def inspect_pdf(paper, page_numbers=None):
    with _pdf(paper) as d:
        selected = list(page_numbers) if page_numbers else list(range(1, d.page_count + 1))
        if len(set(selected)) != len(selected) or any(
                type(i) is not int or i < 1 or i > d.page_count for i in selected):
            raise ValueError("检查页不存在或重复；请使用从 1 开始的实际 PDF 页序")
        pages = []
        for i in selected:
            page = d[i - 1]
            blocks = [
                {"block": j, "box_pt": [round(n, 2) for n in b[:4]], "text": b[4].strip()}
                for j, b in enumerate(_blocks(page), 1)
            ]
            pages.append({"pdf_page": i, "has_selectable_text": bool(blocks), "blocks": blocks})
        return {"pdf_pages": d.page_count,
                "coordinate_space": "unrotated PDF page points [left, top, right, bottom]; not an approved crop",
                "pages": pages}


def read_ledger(path):
    path = Path(path)
    if path.stat().st_size > LEDGER_MAX:
        raise ValueError("证据清单超过 256 KiB")
    def unique(pairs):
        result = {}
        for k, v in pairs:
            if k in result:
                raise ValueError("证据清单不能包含重复字段")
            result[k] = v
        return result
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as e:
        raise ValueError("证据清单须为有效 UTF-8 JSON") from e


def verify_ledger(paper_path, ledger_dict, known_assets=None):
    """Return canonical transport dict; raise ValueError on any required hold.

    Source anchors back the evidence location, not a slide-ready conclusion.
    Crops in the ledger are resolved only against names explicitly supplied by
    the caller (in pack/transport, pass every originally assigned ZIP name).
    """
    if (not isinstance(ledger_dict, dict) or set(ledger_dict) != {"schema", "items"}
            or type(ledger_dict["schema"]) is not int or ledger_dict["schema"] != 1):
        raise ValueError("证据清单仅允许 schema: 1 与 items；不要填页稿或版式")
    items = ledger_dict["items"]
    if not isinstance(items, list) or not 1 <= len(items) <= 240:
        raise ValueError("须列 1–240 个原文证据条目")
    assets = None
    if known_assets is not None:
        assets = set(known_assets)
        if any(not isinstance(a, str) or not ASSET.fullmatch(a) for a in assets):
            raise ValueError("图件名单须使用打包后的 assets/ 文件名")
    out = []
    seen = set()
    text_cache = {}
    with _pdf(paper_path) as d:
        for line, item in enumerate(items, 1):
            label = f"第 {line} 条证据"
            if (not isinstance(item, dict) or not REQUIRED <= set(item)
                    or set(item) - REQUIRED - set(OPTIONAL)):
                raise ValueError(f"{label}：缺字段或含非取证字段")
            tag, kind, i, source = (item[k] for k in ITEM_ORDER[:4])
            if not isinstance(tag, str) or not ID.fullmatch(tag) or tag.casefold() in seen:
                raise ValueError(f"{label}：id 无效或重复")
            seen.add(tag.casefold())
            if not isinstance(kind, str) or kind not in KINDS:
                raise ValueError(f"{label}：kind 无效")
            if type(i) is not int or not 1 <= i <= d.page_count:
                raise ValueError(f"{label}：pdf_page 超出实际 PDF 页序")
            if not _text(source, 1800) or len(_norm(source)) < 12:
                raise ValueError(f"{label}：须提供可定位的连续原文（至少 12 字符，不改写）")
            for key, limit in OPTIONAL.items():
                if key in item and not _text(item[key], limit):
                    raise ValueError(f"{label}：{key} 为空或无效；若原文没有，请省略")
            crop = item.get("crop")
            if crop is not None:
                if not ASSET.fullmatch(crop) or (assets is not None and crop not in assets):
                    raise ValueError(f"{label}：crop 不属于本次原图名单")
                if not (item.get("figure") or item.get("panel")):
                    raise ValueError(f"{label}：引用裁件须注明论文图号或面板")
            if i not in text_cache:
                page = d[i - 1]
                # Keep both PDF reading order and geometry-sorted order. Do not
                # bridge unrelated pages, do OCR, or silently strip punctuation.
                text_cache[i] = tuple(_norm(page.get_text("text", sort=mode)) for mode in (False, True))
            if not any(text_cache[i]):
                raise ValueError(f"{label}：第 {i} 页无可核验文字层，先人工核对或准备可读原文")
            if not any(_norm(source) in text for text in text_cache[i]):
                raise ValueError(f"{label}：锚点不在 PDF 第 {i} 页；核对页码、印字或改用同页连续原文")
            out.append({key: item[key].strip() if isinstance(item[key], str) else item[key]
                        for key in ITEM_ORDER if key in item})
    result = {"schema": 1, "items": out}
    if len(json.dumps(result, ensure_ascii=False).encode("utf-8")) > LEDGER_MAX:
        raise ValueError("证据清单超过 256 KiB")
    return result


validate_ledger = verify_ledger


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="读取 PDF 页上实际可选文字及原始位置")
    inspect.add_argument("pdf", type=Path)
    inspect.add_argument("--page", action="append", type=int, help="可重复指定实际页码")
    validate = commands.add_parser("validate", help="验证并规范化证据条目，不是发布放行")
    validate.add_argument("pdf", type=Path)
    validate.add_argument("ledger", type=Path)
    validate.add_argument("--asset", action="append", help="允许的打包图名，例如 assets/fig1.png")
    for p in (inspect, validate):
        p.add_argument("--output", type=Path, help="指定新文件；不会覆盖已有文件")
    args = parser.parse_args()
    try:
        if args.command == "inspect":
            obj = inspect_pdf(args.pdf, args.page)
        else:
            obj = verify_ledger(args.pdf, read_ledger(args.ledger), args.asset)
        result = json.dumps(obj, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            with args.output.open("x", encoding="utf-8") as f:
                f.write(result)
        else:
            sys.stdout.write(result)
    except (OSError, ValueError) as e:
        parser.exit(1, f"HOLD：{e}\n")


if __name__ == "__main__":
    main()
