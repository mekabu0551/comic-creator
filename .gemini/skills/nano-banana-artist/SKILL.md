---
name: nano-banana-artist
description: >-
  承認されたプロット、SVG構図下書き（およびPNG構図リファレンス）、キャラクター・世界観設定をもとに、
  Nano Banana を使用して漫画画像・原稿を生成・管理するスキル。
  キャラクターの一貫性と承認済み構図を担保したプロンプト・リファレンス設計、コマごとの作画生成、原稿出力（manuscripts/配下）と編集者への納品を行います。
---

# Nano Banana 漫画原稿作成スキル (Nano Banana Artist)

本スキルは、編集者（ユーザー）によって承認されたプロット（`plot/`）、**SVG構図下書き（`draft/`）およびそのPNG変換リファレンス**、キャラクター・世界観設定（`setting/`）をもとに、**Nano Banana** を活用して漫画のコマ画像・原稿を生成・管理するためのスキルです。

---

## 1. 原則と留意事項

- **キャラクターの一貫性 (Character Consistency)**:
  - 必ず `setting/characters/` にあるキャラクター設定シートの「Nano Banana 作画用固定プロンプト」をコマごとのプロンプトに統合します。
  - 同一キャラクターの髪型、目の色、服装、体格のキーワードがブレないように固定します。
- **承認済みSVG下書きに基づく構図再現 (Composition Fidelity)**:
  - 必ず編集者承認済みの `draft/{話数}/{バージョン}/` のSVG下書きと、そこから出力したクリーンなPNG構図リファレンス（`png/ref/`、注釈レイヤー非表示）を参照します。
  - カメラアングル、キャラクターの立ち位置・ポーズ・視線方向、前景〜背景の奥行き、明暗バランス、フキダシ用余白をSVG下書きどおりに継承します。
- **背景・構図の一貫性**:
  - `setting/world/` のロケーション設定に基づいた環境キーワードを使用します。
- **漫画表現・演出のプロンプト化**:
  - 白黒マンガ（モノクロ・スクリーントーン風）またはカラーコミックの画風指定、集中線・効果線・カメラアングルの指定を明確に行います。

---

## 2. 実行手順 (Procedure)

### ステップ 1: プロット・承認済みSVG下書き・設定のインプット
1. **承認済みプロットとSVG下書きの確認**:
   - `plot/{話数}/{バージョン}/plot.md` および `draft/{話数}/{バージョン}/draft.md`、`page_XX.svg` を読み込み、各ページ・コマの構図、登場人物、表情、背景、演出意図を把握します。
   - **前提条件**: 編集者によるSVG下書きの承認（OK）が完了していることを確認します。
2. **PNG構図リファレンスの準備**:
   - `draft/{話数}/{バージョン}/png/ref/` にPNGリファレンスが未生成の場合は、以下を実行して生成します：
     ```bash
     .venv/bin/python scripts/svg_to_png.py draft/{話数}/{バージョン} --mode ref --split-panels
     ```
   - セリフ・フキダシを後工程で載せる場合は `--hide-balloons` を併用し、画像生成時に文字崩れが起きないクリーンな構図ガイドを使用します。
3. **固定プロンプトの抽出**:
   - 登場するキャラクターの固定特徴キーワード（例: `1boy, black messy hair, blue eyes, black gakuran`）を抽出します。
   - 舞台背景の固定特徴キーワード（例: `rainy city street, night, puddles, streetlights`）を抽出します。

### ステップ 2: コマ別 Nano Banana プロンプト＆リファレンス設計
各コマ（またはページ単位）に対して、**PNG構図リファレンス画像** と以下のテキストプロンプトを組み合わせて設計します：

```text
[リファレンス指示] + [スタイル指定] + [キャラクター固定特徴] + [コマ固有のアクション・表情・ポーズ] + [背景・環境] + [カメラアングル・構図] + [ライティング・品質指定]
```

#### プロンプト構成例:
- **構図リファレンス画像**: `draft/ep01/v1/png/ref/page_01_panel_02_ref.png`
- **リファレンス指示**: `Follow the exact layout, camera angle, character pose, framing, and lighting composition of the reference rough draft image; render as finished professional manga artwork without guide lines`
- **スタイル指定**: `manga panel, monochrome comic style, detailed line art, screentone shading`
- **被写体・表情**: `1boy, short black hair, school uniform, looking down at his wristwatch, cold focused expression`
- **背景・構図**: `rainy Tokyo alley at night, dim streetlamp, medium shot, foreground wall frame on right, dramatic shadow, cinematic composition`

### ステップ 3: 画像生成と保存管理
- 原稿画像および生成時に使用したプロンプト・リファレンスログを以下のディレクトリに保存します。
- **保存ディレクトリ**: `manuscripts/{話数}/{バージョン}/`
  - 画像ファイル命名規則: `page_{ページ番号}_panel_{コマ番号}.png` （またはページ単位で `page_{ページ番号}.png`）
  - プロンプト記録ファイル: `manuscripts/{話数}/{バージョン}/prompts.md`

#### `prompts.md` の記録例:
```markdown
# 第〇話 作画プロンプト記録 (v1)

- **参照プロット**: `plot/ep01/v1/plot.md`
- **参照SVG下書き**: `draft/ep01/v1/`

## ページ 1 - コマ 1
- **生成ファイル**: `page_01_panel_01.png`
- **構図リファレンス**: `draft/ep01/v1/png/ref/page_01_panel_01_ref.png`
- **プロンプト**: `Follow the exact composition and perspective of the reference rough draft. manga panel, wide high-angle shot, rainy old city alley, single streetlamp light cone, puddle reflection, monochrome manga lineart, screentone shading`
- **調整メモ**: 下書きの1点透視と街灯の光円錐を維持しつつ、雨の質感を強調。

## ページ 1 - コマ 2
- **生成ファイル**: `page_01_panel_02.png`
- **構図リファレンス**: `draft/ep01/v1/png/ref/page_01_panel_02_ref.png`
- **プロンプト**: `Follow the exact framing and pose of the reference rough draft. manga panel, 1boy, messy black hair, school uniform, looking down at wristwatch, foreground silhouette on right edge, medium close up`
...
```

### ステップ 4: 完成原稿の編集者（ユーザー）最終確認
1. 生成された原稿画像・コマ画像を一覧化し、プロットの意図が表現されているかを確認します。
2. 編集者に成果物を提示し、絵の整合性、表情のニュアンス、作画クオリティについて確認を依頼します。
3. 修正が必要なコマがあれば、プロンプトを微調整して再生成を行います。
