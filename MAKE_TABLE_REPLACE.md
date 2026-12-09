# MAKE_TABLE_REPLACE — 表変換の標準仕様変更

対象：Regex-Pad（レジパ）・wp-converter（wp-conv）

## 1. 目的

WordPressの標準テーブルブロック（`wp:table`）を新規生成する方式をやめ、カスタムHTMLブロック（`wp:html`）を標準とする。表の内容に応じて横幅と列幅を調整し、記事本文からのはみ出しを抑える。既存の変換入口、表データ、装飾の編集機能は維持する。

## 2. 標準の外部構造

以下を新規変換時の標準テンプレートとする。インデント・改行は読みやすさのためのものであり、style属性内の改行を除去して出力してもよい。

```html
<!-- wp:html -->
<div class="wp-converter-table-scroll"
    style="
        display:inline-block;
        width:auto;
        max-width:100%;
        overflow-x:auto;
        box-sizing:border-box;
        margin:1.5em 0;
    ">
    <figure class="wp-block-table"
        style="
            margin:0;
            width:auto;
            max-width:100%;
        ">
        <table style="
            display:table;
            border-collapse:collapse;
            width:auto;
            max-width:100%;
            table-layout:auto;
            white-space:normal;
            overflow-wrap:anywhere;
            word-break:normal;
        ">
            <!-- ここにthead・tbodyを生成する -->
        </table>
    </figure>
</div>
<!-- /wp:html -->
```

| 階層 | 役割 |
|---|---|
| div | 内容に合わせた収納幅、最大幅、横スクロール、外側の余白 |
| figure | 表のまとまり、余白の初期化 |
| table | 表本体の幅、列幅の自動配分、折り返し、枠線の統合 |
| th・td | 各セルの配色、枠線、内側の余白、文字配置 |

`wp-block-table` はCSSクラスであり、`wp:table` ブロックコメントではない。ただしテーマのCSSが適用されるため、実プレビューで確認する。

## 3. データセル（td）の標準仕様

ユーザー指定の設定をそのまま採用する。

```html
<td style="
    background-color:#FFFFFF;
    color:#333333;
    border:1px solid #CCCCCC;
    padding:10px;
    text-align:left;
    vertical-align:top;
    white-space:normal;
    overflow-wrap:anywhere;
">セルの内容</td>
```

上下方向の中央揃えは `vertical-align:middle;`、左右方向の中央揃えは `text-align:center;` とする。今回の標準は明示指定どおり `top` と `left` を維持し、必要に応じて編集時に変更できるようにする。

## 4. 見出しセル（th）の扱い

見出しセルの配色・文字配置は今回新たに指定されていないため、現行の標準設定を維持する。折り返し設定はtdと同様に `white-space:normal;overflow-wrap:anywhere;` を追加する方針を提案する。既存のMarkdown表の列揃え指定や個別装飾との優先順位は既存仕様を確認し、明示的な指定を失わないようにする。

## 5. 改行タグとエスケープ処理

昨日の実運用で、Markdown表のセル内に記述した `<br>` が `&lt;br&gt;` に変換される問題が発生した。表変換の関連改修として、次を検討する。

- 通常の表セルに記述された `<br>`、`<br/>`、`<br />` は改行タグとして保持する（出力は `<br>` に統一してもよい）。
- インラインコードやコードブロック内のタグ、意図的にエスケープした文字列は表示用のまま保持する。
- HTML全体の無条件アンエスケープは行わない。
- カスタムHTML内に通常段落向けのstrong装飾を自動挿入しない。利用者が明示した装飾は保持する。

この節は関連する追加改善案であり、今回指定されたCSS変更とは分けて検証する。

## 6. 実装手順

1. 両プロジェクトのAGENTS.mdと既存の表変換処理・テンプレート・JSON辞書・テストを確認する。
2. Markdown表からWordPress用HTMLを生成する共通処理を特定する。Regex-PadのCSV/TSV/SSVからMarkdown表を作る処理そのものは不要に変更しない。
3. 外部構造とtdの標準テンプレートを上記に更新する。設定がJSONで管理されている場合は既存の仕組みを優先する。
4. 旧テンプレートの `width:max-content;min-width:100%` や固定レイアウト指定が新規標準出力に残らないことを確認する。
5. `<!-- wp:html -->` と `<!-- /wp:html -->` の対応を確認し、`wp:table` のブロックコメントを新規生成しない。
6. 両アプリで同じ入力を変換し、仕様が一致することを確認する。既存記事の自動一括書き換えは行わない。
7. テスト後、README・SCRIPT_STEPS.mdなど、プロジェクトの運用文書を更新する。

## 7. 確認項目・受入条件

| 確認項目 | 期待結果 |
|---|---|
| 短い2列表 | 必要以上に本文幅いっぱいに広がらない |
| 長い説明を含む2列表 | 内容に応じて列幅を調整し、折り返す |
| 5列以上の比較表 | 本文領域を超える場合は収納領域内で横スクロールできる |
| 狭い画面 | 文章の折り返し、必要時の横スクロールが機能する |
| セル配置 | 左揃え・上揃え・padding 10px が標準 |
| 枠線・配色 | 指定されたtdの設定が出力される |
| ブロック構造 | カスタムHTMLの開始・終了コメントが正しく対応する |
| 既存機能 | 表データ、見出し、列揃え指定、明示的な装飾が失われない |
| 改行処理（追加改善時） | 通常のbrは改行、コード中のbrは文字表示になる |

レジパの簡易プレビュー・Linterに加え、キャリカクの実際のWordPressプレビューで確認する。`max-width:100%` だけで全ての表が必ず収まるとは限らないため、外側divのスクロールも確認する。テーマのCSS（figureのoverflowやtableのwidth等）による干渉があれば個別に調査する。

## 8. 作業範囲と未確認事項

本書は改修依頼・仕様書であり、両アプリのソースコードやJSON辞書への変更はまだ行っていない。実際のファイル名・関数名・設定キーは未確認のため、実装時に特定する。thの追加折り返し設定、改行タグの処理、不要なstrong装飾の抑制は関連提案として明記したもので、今回指定された標準CSSと区別して扱う。
