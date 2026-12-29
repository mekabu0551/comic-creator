#!/usr/bin/env python3
"""
SVG Draft to PNG Converter & Validator for comic-creator

SVG構図下書き（draft/{話数}/{バージョン}/page_XX.svg）を検証し、
編集者レビュー用PNG（全レイヤー表示）および
Nano Banana 構図リファレンス用PNG（注釈・ガイド自動非表示、ページ単位・コマ単位切り出し対応）
へ変換するスクリプトです。
"""

import argparse
import copy
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Tuple

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)

RECOMMENDED_LAYERS = [
    "layer-page-guides",
    "layer-panels-bg",
    "layer-perspective",
    "layer-scene-bg",
    "layer-lighting",
    "layer-characters",
    "layer-effects",
    "layer-panel-borders",
    "layer-balloons",
    "layer-annotations",
]

DEFAULT_REF_HIDDEN_LAYERS = {
    "layer-page-guides",
    "layer-perspective",
    "layer-annotations",
}


def strip_ns(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def parse_number(value: Optional[str], default: float = 0.0) -> float:
    if not value:
        return default
    match = re.match(r"^\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)", value)
    return float(match.group(1)) if match else default


def parse_viewbox(root: ET.Element) -> Tuple[float, float, float, float]:
    vb = root.attrib.get("viewBox")
    if vb:
        parts = [float(x) for x in re.split(r"[\s,]+", vb.strip()) if x]
        if len(parts) == 4:
            return parts[0], parts[1], parts[2], parts[3]
    width = parse_number(root.attrib.get("width"), 1000.0)
    height = parse_number(root.attrib.get("height"), 1414.0)
    return 0.0, 0.0, width, height


def compute_element_bbox(elem: ET.Element) -> Optional[Tuple[float, float, float, float]]:
    """<rect>, <polygon>, <polyline> または <path>（単純座標）からバウンディングボックスを算出"""
    tag = strip_ns(elem.tag)
    if tag == "rect":
        x = parse_number(elem.attrib.get("x"), 0.0)
        y = parse_number(elem.attrib.get("y"), 0.0)
        w = parse_number(elem.attrib.get("width"), 0.0)
        h = parse_number(elem.attrib.get("height"), 0.0)
        if w > 0 and h > 0:
            return x, y, w, h
    elif tag in ("polygon", "polyline"):
        pts_raw = elem.attrib.get("points", "").strip()
        nums = [float(n) for n in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", pts_raw)]
        if len(nums) >= 4 and len(nums) % 2 == 0:
            xs = nums[0::2]
            ys = nums[1::2]
            min_x, max_x = min(xs), max(xs)
            min_y, max_y = min(ys), max(ys)
            if max_x > min_x and max_y > min_y:
                return min_x, min_y, max_x - min_x, max_y - min_y
    elif tag == "path":
        d = elem.attrib.get("d", "")
        # 絶対座標ベース（M/L/H/V）の簡易フォールバック
        nums = [float(n) for n in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", d)]
        if len(nums) >= 4:
            xs = nums[0::2]
            ys = nums[1::2]
            min_x, max_x = min(xs), max(xs)
            min_y, max_y = min(ys), max(ys)
            if max_x > min_x and max_y > min_y:
                return min_x, min_y, max_x - min_x, max_y - min_y
    return None


def find_panels(root: ET.Element) -> List[Tuple[str, Tuple[float, float, float, float]]]:
    """data-panel 属性を持つ要素からコマ一覧とバウンディングボックスを取得"""
    panels: Dict[str, Tuple[float, float, float, float]] = {}
    for elem in root.iter():
        panel_id = elem.attrib.get("data-panel")
        if not panel_id:
            continue
        bbox = compute_element_bbox(elem)
        if bbox is not None:
            panels[panel_id] = bbox

    def sort_key(item: Tuple[str, Tuple[float, float, float, float]]):
        pid = item[0]
        return (0, int(pid)) if pid.isdigit() else (1, pid)

    return sorted(panels.items(), key=sort_key)


def validate_svg(svg_path: Path) -> Tuple[ET.Element, List[str], List[Tuple[str, Tuple[float, float, float, float]]]]:
    """SVGのXML構造、レイヤーID、clipPath参照、data-panelを検証"""
    tree = ET.parse(svg_path)
    root = tree.getroot()
    warnings: List[str] = []

    if strip_ns(root.tag) != "svg":
        raise ValueError(f"ルート要素が <svg> ではありません: {root.tag}")

    ids = {elem.attrib["id"] for elem in root.iter() if "id" in elem.attrib}
    for layer_id in RECOMMENDED_LAYERS:
        if layer_id not in ids:
            warnings.append(f"推奨レイヤー '{layer_id}' が見つかりません")

    # clip-path="url(#...)" の参照チェック
    for elem in root.iter():
        cp = elem.attrib.get("clip-path", "")
        match = re.search(r"url\(#([^)]+)\)", cp)
        if match and match.group(1) not in ids:
            warnings.append(f"未定義の clip-path 参照: #{match.group(1)}")

    panels = find_panels(root)
    if not panels:
        warnings.append("data-panel 属性付き要素が見つかりません（--split-panels 利用時に必要）")

    return root, warnings, panels


def prepare_svg_variant(
    root: ET.Element,
    hidden_layers: set,
    crop_bbox: Optional[Tuple[float, float, float, float]] = None,
    scale: float = 1.0,
    add_white_bg: bool = False,
    clean_ref_styles: bool = False,
) -> bytes:
    """指定レイヤー非表示・クロップ・スケールを適用したSVGバイト列を生成"""
    cloned = copy.deepcopy(root)
    vx, vy, vw, vh = parse_viewbox(cloned)

    for elem in cloned.iter():
        elem_id = elem.attrib.get("id")
        if elem_id in hidden_layers:
            elem.attrib["display"] = "none"

    if clean_ref_styles:
        # リファレンス画像に赤・オレンジの矢印が混入しないよう調整（顔向き十字は控えめなグレーに統一）
        ref_style = ET.Element(f"{{{SVG_NS}}}style")
        ref_style.text = (
            "\n.gaze-line { display: none !important; }\n"
            ".char-guide { stroke: #64748b !important; opacity: 0.45 !important; }\n"
        )
        defs = cloned.find(f"{{{SVG_NS}}}defs")
        if defs is not None:
            defs.append(ref_style)
        else:
            cloned.insert(0, ref_style)

    if crop_bbox is not None:
        cx, cy, cw, ch = crop_bbox
        cloned.attrib["viewBox"] = f"{cx:g} {cy:g} {cw:g} {ch:g}"
        target_w, target_h = cw * scale, ch * scale
    else:
        cx, cy, cw, ch = vx, vy, vw, vh
        target_w, target_h = vw * scale, vh * scale

    cloned.attrib["width"] = f"{int(round(target_w))}"
    cloned.attrib["height"] = f"{int(round(target_h))}"

    if add_white_bg:
        bg_rect = ET.Element(
            f"{{{SVG_NS}}}rect",
            {
                "x": f"{cx:g}",
                "y": f"{cy:g}",
                "width": f"{cw:g}",
                "height": f"{ch:g}",
                "fill": "#ffffff",
            },
        )
        # <defs> や <title> の直後に挿入
        insert_idx = 0
        for idx, child in enumerate(list(cloned)):
            if strip_ns(child.tag) in ("title", "desc", "defs"):
                insert_idx = idx + 1
            else:
                break
        cloned.insert(insert_idx, bg_rect)

    return ET.tostring(cloned, encoding="utf-8", xml_declaration=True)


def detect_renderer() -> Optional[str]:
    """利用可能なSVG->PNGレンダラを自動検出"""
    try:
        import cairosvg  # noqa: F401
        return "cairosvg"
    except ImportError:
        pass
    for cmd in ("rsvg-convert", "resvg", "inkscape"):
        if shutil.which(cmd):
            return cmd
    return None


def render_svg_bytes_to_png(svg_bytes: bytes, output_path: Path, renderer: str) -> None:
    """検出されたレンダラでSVGバイト列をPNGファイルに書き出す"""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if renderer == "cairosvg":
        import cairosvg
        cairosvg.svg2png(bytestring=svg_bytes, write_to=str(output_path))
        return

    with tempfile.NamedTemporaryFile(suffix=".svg", delete=False) as tmp:
        tmp.write(svg_bytes)
        tmp_path = Path(tmp.name)

    try:
        if renderer == "rsvg-convert":
            subprocess.run(
                ["rsvg-convert", "-o", str(output_path), str(tmp_path)],
                check=True,
                capture_output=True,
            )
        elif renderer == "resvg":
            subprocess.run(
                ["resvg", str(tmp_path), str(output_path)],
                check=True,
                capture_output=True,
            )
        elif renderer == "inkscape":
            subprocess.run(
                ["inkscape", str(tmp_path), "--export-type=png", f"--export-filename={output_path}"],
                check=True,
                capture_output=True,
            )
        else:
            raise RuntimeError(f"未対応のレンダラです: {renderer}")
    finally:
        tmp_path.unlink(missing_ok=True)


def resolve_input_svgs(args, base_dir: Path) -> Tuple[List[Path], Path]:
    """入力対象SVGファイル一覧と既定の出力先ディレクトリを解決"""
    if args.path:
        target = Path(args.path)
        if not target.is_absolute():
            target = base_dir / target
    elif args.episode and args.version:
        target = base_dir / "draft" / args.episode / args.version
    else:
        print("エラー: 変換対象のSVGファイルまたはディレクトリを指定してください。")
        print("例: .venv/bin/python scripts/svg_to_png.py draft/ep01/v1")
        print("    .venv/bin/python scripts/svg_to_png.py --episode ep01 --version v1")
        sys.exit(1)

    if not target.exists():
        print(f"エラー: 指定されたパスが存在しません: {target}")
        sys.exit(1)

    if target.is_file():
        if target.suffix.lower() != ".svg":
            print(f"エラー: SVGファイルではありません: {target}")
            sys.exit(1)
        out_dir = Path(args.output) if args.output else target.parent / "png"
        return [target], out_dir

    svgs = sorted(p for p in target.iterdir() if p.is_file() and p.suffix.lower() == ".svg")
    if not svgs:
        print(f"エラー: ディレクトリ内に .svg ファイルが見つかりません: {target}")
        sys.exit(1)

    out_dir = Path(args.output) if args.output else target / "png"
    return svgs, out_dir


def main() -> None:
    base_dir = Path(__file__).resolve().parent.parent

    parser = argparse.ArgumentParser(
        description="Validate SVG manga drafts and export PNGs for editor review and Nano Banana reference."
    )
    parser.add_argument("path", nargs="?", help="Target SVG file or draft directory (e.g. draft/ep01/v1)")
    parser.add_argument("-e", "--episode", help="Episode name/number (e.g. ep01)")
    parser.add_argument("-v", "--version", help="Version name/number (e.g. v1)")
    parser.add_argument("-o", "--output", help="Output PNG root directory (default: <draft_dir>/png)")
    parser.add_argument(
        "--mode",
        choices=["both", "review", "ref"],
        default="both",
        help="Output mode: review (all layers), ref (clean composition reference), or both (default)",
    )
    parser.add_argument(
        "--split-panels",
        action="store_true",
        help="Also export cropped per-panel PNGs using data-panel elements",
    )
    parser.add_argument(
        "--hide-balloons",
        action="store_true",
        help="Hide layer-balloons in ref mode (useful when lettering is added after generation)",
    )
    parser.add_argument(
        "--keep-perspective",
        action="store_true",
        help="Keep layer-perspective visible in ref mode",
    )
    parser.add_argument(
        "--scale",
        type=float,
        default=1.5,
        help="Output resolution scale multiplier (default: 1.5)",
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Validate SVG structure, layers, and panels without rendering PNGs",
    )

    args = parser.parse_args()
    svg_files, out_dir = resolve_input_svgs(args, base_dir)

    renderer: Optional[str] = None
    if not args.validate_only:
        renderer = detect_renderer()
        if not renderer:
            print("エラー: 利用可能な SVG→PNG 変換バックエンドが見つかりません。")
            print("以下のコマンドで cairosvg をインストールしてください:")
            print("  .venv/bin/pip install -r requirements.txt")
            print("（またはシステムに rsvg-convert / resvg / inkscape を導入してください）")
            sys.exit(1)
        print(f"使用レンダラ: {renderer}")

    ref_hidden = set(DEFAULT_REF_HIDDEN_LAYERS)
    if args.keep_perspective:
        ref_hidden.discard("layer-perspective")
    if args.hide_balloons:
        ref_hidden.add("layer-balloons")

    total_exported = 0

    for svg_path in svg_files:
        print(f"\n[検査] {svg_path}")
        try:
            root, warnings, panels = validate_svg(svg_path)
        except Exception as exc:
            print(f"  エラー: SVGパース/検証に失敗しました: {exc}")
            sys.exit(1)

        print(f"  検出コマ数: {len(panels)} 件 ({', '.join(p[0] for p in panels) if panels else 'なし'})")
        for warn in warnings:
            print(f"  [警告] {warn}")

        if args.validate_only:
            continue

        assert renderer is not None
        stem = svg_path.stem

        # レビュー用PNG（全レイヤー表示）
        if args.mode in ("both", "review"):
            review_path = out_dir / "review" / f"{stem}_review.png"
            review_bytes = prepare_svg_variant(root, hidden_layers=set(), scale=args.scale)
            render_svg_bytes_to_png(review_bytes, review_path, renderer)
            print(f"  [出力: review] {review_path}")
            total_exported += 1

        # Nano Banana 構図リファレンス用PNG（クリーン出力）
        if args.mode in ("both", "ref"):
            ref_page_path = out_dir / "ref" / f"{stem}_ref.png"
            ref_bytes = prepare_svg_variant(
                root,
                hidden_layers=ref_hidden,
                scale=args.scale,
                add_white_bg=True,
                clean_ref_styles=True,
            )
            render_svg_bytes_to_png(ref_bytes, ref_page_path, renderer)
            print(f"  [出力: ref(page)] {ref_page_path}")
            total_exported += 1

            if args.split_panels:
                for panel_id, bbox in panels:
                    panel_path = out_dir / "ref" / f"{stem}_panel_{panel_id}_ref.png"
                    panel_bytes = prepare_svg_variant(
                        root,
                        hidden_layers=ref_hidden,
                        crop_bbox=bbox,
                        scale=args.scale,
                        add_white_bg=True,
                        clean_ref_styles=True,
                    )
                    render_svg_bytes_to_png(panel_bytes, panel_path, renderer)
                    print(f"  [出力: ref(panel {panel_id})] {panel_path}")
                    total_exported += 1

    if args.validate_only:
        print(f"\n検証完了: {len(svg_files)} 件のSVGを確認しました。")
    else:
        print(f"\n変換完了: 合計 {total_exported} 件のPNGを出力しました ({out_dir})")


if __name__ == "__main__":
    main()
