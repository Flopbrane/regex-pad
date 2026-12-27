# Preview and release checks / プレビューと配布確認

Normal local packaging: `build.ps1`. Source/security validation: `build312.ps1`
or `build314.ps1`. Normal packaging does not certify that known Qt issues are fixed.
通常のローカル作成は`build.ps1`、ソース・監査を含む検証は`build312.ps1`または`build314.ps1`です。
通常作成でも資材・データ保全の確認は維持し、既知のQt問題を修正済みとは扱いません。
検証用の2スクリプトは現在ローカル専用です。公開用build.ps1はそれらに依存しません。

This guide describes source behavior. Check the release notes for EXE availability.
Previews use a disposable local WordPress environment and do not rewrite the editor source.
Keep a copy of important documents and verify the final result on your actual site.

表示用の制限はプレビュー出力に適用し、エディターの本文・未保存状態を変更しません。
大切な原稿の控えを保持し、実サイトへ移す際はコードと表示の両方を確認してください。

External resources and HTTP(S) links are restricted by default. In the View menu,
**Preview external access** grants images/CSS and links separately for this window.
Enable these options only for content you trust. Changing permissions stops current
preview work and applies to the next preview. Close and reopen existing static pages.

「表示 → プレビューの外部アクセス」で、外部の画像・CSS等とHTTP(S)リンクを別々に許可できます。
必要な場合だけ選んでください。許可は保存せず、ウィンドウを閉じると解除します。
変更時には処理を停止します。既に開いた静的ページは閉じて再表示してください。
スクリプト・能動的な埋め込み・フォーム送信は、これらを許可しても有効になりません。

Automated checks support release decisions. Verify display, cancellation and normal
operation on the intended hardware before distributing a complete application folder.
Use a clean distribution directory when older private records are present.

自動検査に加え、対象の実機で表示・中止・通常操作を確認してから配布を判断します。
以前の出力にローカル専用記録が含まれる場合は、新しい配布先フォルダーを使ってください。
個別環境の監査結果・診断ログ・詳しい作業記録はローカルに保管し、公開資料と配布物から除外します。
非公開の原稿・認証情報・未確認の詳しい再現情報を、公開Issue等へ添付しないでください。
