# Regex Pad 開発計画・作業記録

<!-- dump-analysis-20261226:start -->
## 2026-12-26 ミニダンプ直接解析の追記（16:37 JST）

依頼：コピーされた122626-34078-01.dmpを解析し、「脆弱性対策.md」「SCRIPT_STEPS.md」の両方に記録する。

**結論：WindowsのSystemワーカースレッドが、キャッシュされたファイルの後処理からNTFSのクローズ処理を経由し、nt!FsRtlUninitializeOplock+0x2bfで不正ポインターを読み取って停止したことを直接確認した。発生箇所・処理経路は確認済み。根本原因となったドライバー／OS不具合／メモリ破損の発生元、対象ファイル・ドライブは未特定。**

前節の「ダンプ本体はアクセス拒否で未解析」は当時の履歴。利用者によるコピー後、今回の直接解析でそのBLOCKEDは解消した。Windows保護フォルダー内の元ファイルやACLは変更していない。

### 入力と解析環境

- 入力：D:\PC\Python\regex_pad_project\install_records\reboot_20261226\dump_inbox\122626-34078-01.dmp
- サイズ：228352 bytes。形式：Mini Kernel Dump（主にレジスターとスタックを含む小さいダンプ）。
- SHA-256：6f2f1bedfba7edeb620dd4955f4a9b46be48e08d8e68e2dc6d908edb4a1235f1。解析前後で一致。
- 既に利用者が起動していたWinDbgパッケージMicrosoft.WinDbg_1.2606.22001.0のamd64/cdb.exeを使用。AuthenticodeはValid、署名者Microsoft Corporation。エンジン10.0.29617.1000 AMD64。
- 公式シンボルはhttps://msdl.microsoft.com/download/symbolsから取得し、install_records/reboot_20261226/symbolsへ保存。nt／Ntfs／FLTMGRのPDBシンボルを解決。確認ログにWRONG_SYMBOLS／mismatchedの表示はない。
- 開始時に別途ダウンロードしていたMicrosoftデバッガーの取得は、既存の署名済みCDBを確認後に中止。未使用の自分の一時ダウンロードファイルだけを削除。新たなシステムインストールやアプリ依存の追加はしていない。
- ダンプを外部の解析サイトへ送信する操作は行っていない。

### ダンプで確認した事実

| 項目 | 直接解析の結果 |
|---|---|
| クラッシュ時刻 | 2026-12-26 13:49:30.091 JST |
| 稼働時間 | 9 days 7:29:44.883 |
| 停止コード | SYSTEM_THREAD_EXCEPTION_NOT_HANDLED、0x7E |
| 例外 | 0xC0000005、読み取りアクセス違反 |
| 発生箇所 | nt!FsRtlUninitializeOplock+0x2bf、0xfffff80077edfc5f |
| 障害分類 | AV_nt!FsRtlUninitializeOplock（前回のApplication WER分類とも一致） |
| 実行主体 | PROCESS_NAME=System、所有プロセスPID4、システムワーカースレッド |
| 例外コンテキスト | rbx=fbffc28698d70d30、命令mov rsi,qword ptr [rbx+0B8h]。不正なアドレスを参照している |
| 例外レコードの読取先表示 | ffffffffffffffff。上記レジスター・命令と併せて記録し、これだけでRAM故障等を判定しない |
| カーネルimage | ntkrnlmp.exe 10.0.26100.10248 |
| Ntfs.sys | 10.0.26100.10248 |
| FLTMGR.SYS | 10.0.26100.9974。コンポーネント版の違いだけで不整合や原因とは判定しない |

ダンプ内の時刻13:49:30.091は、前回Event6008が報告した前回終了時刻13:40:26とは異なる。クラッシュ時刻の根拠はダンプの値として明示し、13:40:26を例外発生の確定時刻には使わない。OS起動13:50:22との前後関係は整合する。

### 呼び出しスタックと解釈

主要な呼出経路（呼び出し元から停止箇所へ）：

    nt!ExpWorkerThread
      → nt!MiSegmentDereferenceWorker
      → nt!MiRemoveUnusedSegments / MiDeleteCachedEntries等
      → nt!MiSegmentDelete
      → nt!IopDeleteFile
      → FLTMGR!FltpDispatch
      → Ntfs!NtfsFsdClose / NtfsCommonClose
      → Ntfs!NtfsDecrementCloseCounts / NtfsTeardownStructures
      → Ntfs!NtfsDeleteScb
      → nt!FsRtlUninitializeOplock+0x2bf（読み取りアクセス違反）

- ファイルに関するキャッシュ／オブジェクトの後処理中に、NTFSのクローズ処理からoplock解放処理へ進んで停止した経路を確認できた。関数名中のDeleteだけで利用者ファイルを削除していたとは判断しない。
- 現在の例外スタックにはPython、PySide6、Regex-Padのユーザーモード実行箇所は現れていない。アプリの通常例外による終了ではなく、Windowsカーネル側の停止である。
- ただしユーザーモードのI/Oが契機だった可能性、別ドライバーによる先行した状態破壊、OS不具合、ハードウェア由来のメモリ破損等は、この小さいダンプでは区別できない。依存更新や特定アプリが原因だった／無関係だったと断定しない。
- スタックにあるFLTMGRはWindowsのフィルターマネージャー。Defender、クラウド同期等の特定ミニフィルターが原因という証拠にはならない。スタックに特定ドライバー名がないことだけで関与を除外しない。
- WinDbgのIMAGE_NAME=ntkrnlmp.exeは停止箇所のモジュールを示す。ntkrnlmp.exeが破損した、Windows本体のバグだ、という根本原因の確定ではない。
- 対象ファイル名、関係したボリューム、Dドライブの故障かどうかは特定できていない。再起動後のNULファイルやWinError1392も、物理ディスク故障の証明にはならない。

### 実行した解析と限界

- .bugcheck、.time、vertarget、!analyze -vで停止コード・時刻・分類を確認。
- .exr 0xffffa80c03126e88、.cxr 0xffffa80c03126680、kvで例外・レジスター・シンボル付きスタックを確認。
- !threadでSystem所有スレッドを確認。IRP等は必要なメモリがダンプに含まれず読めない箇所があった。これはログ上のメモリ読取制限であり、追加のディスク故障の証拠ではない。
- lmvm nt／Ntfs／FLTMGRでモジュール版とシンボルを確認。
- !blackboxntfsはNo NTFS Blackbox dump file data found、!blackboxbsdはNo bootstat stream。!blackboxpnpから追加の原因情報は得られなかった。
- 初回CDBでは!analyze -v／例外／スタック確認を完了後、不要な全モジュール時刻列挙lm t nを途中で中止（そのプロセスは中断終了）。cdb-analysis.logに主要結果を保存。
- 必要な例外・スタック・3モジュール・Blackbox確認に絞った再実行は終了コード0で完了（cdb-focused.log）。初回コマンド列全体を正常終了したとは記録しない。
- このダンプだけから、不正ポインターがいつ誰によって作られたかを遡ることはできない。根本原因特定はUNVERIFIED。

### 次に調べる項目と今回の作業範囲

1. Windows更新・ストレージ／ファイルシステム関連ドライバー・ミニフィルターの更新履歴と、再発時の操作・時刻を照合する。今回一致する修正KBや特定の原因ドライバーは確認できていない。
2. 再発時は追加のカーネルメモリダンプ等で、IRP・ファイルオブジェクト・プール・フィルターの状態を確認できるようにすることを検討する。現在は小さいメモリダンプ設定のまま。
3. 過去の0x1A等も含めて再発傾向を評価し、必要ならメモリ／ストレージ診断を別工程で検討する。現在の結果だけでRAMやSSDの交換を勧める根拠はない。

今回行ったのは読み取り解析と記録更新。Windows設定変更、ドライバー削除・更新、Defender停止、Driver Verifier、chkdsk修復、メモリ診断や再起動は実施していない。アプリソース・依存環境・EXEも変更していない。

### 記録・検証結果

- 解析本文を「脆弱性対策.md」「SCRIPT_STEPS.md」の両方に同一内容で追加し、前回のログ調査・脆弱性対策・作業前変更を保持する。
- 証拠：install_records/reboot_20261226/cdb-analysis.log、cdb-focused.log、dump-analysis-summary.json、debugger-provenance.json。前回のSystem.json／Application.json等も保持。
- 検証：入力ダンプSHA-256不変、2文書の追記一致・既存本文保持、他の変更済みファイル不変、git diff --checkを確認。今回は記録のみの変更なのでpytest/Ruff/Pyrightは再実行していない。
- 状態：ダンプ直接解析PASS、Windowsログとの障害分類照合PASS、根本原因・対象ファイル／ドライブ特定UNVERIFIED。原因解消・再発防止完了とは扱わない。

参考：[Microsoft 0x7E](https://learn.microsoft.com/en-us/windows-hardware/drivers/debugger/bug-check-0x7e--system-thread-exception-not-handled)、[FsRtlUninitializeOplock](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/ntifs/nf-ntifs-_fsrtl_advanced_fcb_header-fsrtluninitializeoplock)。

<!-- user-windbg-confirmation-20261226 -->
### 利用者提供のWinDbg表示との追加照合

利用者提供の「貼り付けたテキスト.txt」を確認。!analyze -vの出力まで含まれ、0x7E／0xC0000005、PROCESS_NAME=System、nt!FsRtlUninitializeOplock+0x2bf、NTFSクローズ経路、FAILURE_BUCKET_ID=AV_nt!FsRtlUninitializeOplockがこちらの直接解析と一致した。根本原因未確定という結論は変更しない。

Unable to get PEB pointerやTimestamp: unavailable等の表示だけで、新たなクラッシュやドライバー破損とは判断しない。小さいダンプや選択したコンテキストで読める情報には制約がある。列挙されたドライバーの存在も、そのドライバーが原因である証拠にはならない。追加のデバッガーコマンド入力を利用者へ依頼する必要はない。

原文をinstall_records/reboot_20261226/user-windbg-output-20261226.txtに保存し、添付原文とのSHA-256一致を確認した。この追記は記録のみで、アプリ・OS・依存環境は変更していない。

<!-- dump-analysis-20261226:end -->

<!-- reboot-investigation-20261226:start -->
## 2026-12-26 突然の再起動の原因調査（Windowsログ・ダンプ読取制限あり）

依頼：今回の突然の再起動をミニダンプとWindowsログから調査し、本書ともう一方の記録ファイルの両方に結果を残す。

**暫定結論：システムスレッドのアクセス違反によるカーネルクラッシュ。Windows自動解析の障害分類は AV_nt!FsRtlUninitializeOplock。ファイルシステムのoplock解放処理周辺が調査対象だが、原因ドライバー・根本原因は未確定。ミニダンプ本体はアクセス拒否のため未解析。**

### 取得した証拠・時系列（JST）

| 時刻・記録 | 確認結果 |
|---|---|
| EventLog6008が報告した前回終了時刻 | 2026-12-26 13:40:26。この値だけで例外発生の正確な瞬間とは断定しない |
| Win32_OperatingSystemの起動時刻 | 13:50:22.500 |
| System / volmgr161 / 13:50:25.289 | ダンプ生成エラー、BugCheckProgress 0x00020044 |
| System / volmgr162 / 13:50:25.331 | ダンプ生成成功。161もあるため、どの処理が失敗したか・ダンプの完全性は未確定 |
| System / Kernel-Power41 / Record56183 | BugcheckCode126（16進0x7E）、PowerButtonTimestamp0、SleepInProgress0、LongPowerButtonPressDetected=false |
| System / WER-SystemErrorReporting1001 / 13:50:56.313 | 0x0000007e (0xffffffffc0000005, 0xfffff80077edfc5f, 0xffffa80c03126e88, 0xffffa80c03126680) |
| Application / WER1001 / Record63330 / 13:51:23.485 | EventName=BlueScreen、Bucket=AV_nt!FsRtlUninitializeOplock |
| 同一インシデントの照合 | ReportId=1cc8364c-b456-494b-9152-3a7a03a1bf3d、停止コードと全パラメーターが一致 |
| ダンプのメタデータ | C:\Windows\Minidump\122626-34078-01.dmp、228352 bytes、更新13:50:53。存在・サイズは確認できたが内容は読めない |

0x7EはSYSTEM_THREAD_EXCEPTION_NOT_HANDLED、例外0xC0000005はメモリアクセス違反。Windowsの自動解析はカーネル側のFsRtlUninitializeOplock付近を示している。同関数はファイルアクセス調整用のoplockを解放する処理に関係する。AVという分類はアクセス違反を示し、ウイルス対策ソフトが原因という意味ではない。

### ログから分かった点と限界

- 対象PCはWindows11 Home 26H2、10.0.26300.10253。CrashControlはAutoReboot=1、CrashDumpEnabled=3（小さいメモリダンプ）。設定は読み取りのみで変更していない。
- 自動再起動が有効なため、停止画面を確認する前に再起動した可能性はある。ただし画面が表示されなかった理由は特定できていない。
- 13:20～14:00のSystem253件・Application50件を取得。調査範囲内に、この再起動を説明する予定再起動の1074／正常終了6006は見当たらない。Kernel-Power41だけで電源故障とは判定しない。
- 12/25 00:00～12/26 14:00にSystemのWHEA、disk、Ntfs、stornvme、storahci、storport、Display、nvlddmkm等を照合。抽出9件はNTFS98の正常通知で、当該抽出範囲にハードウェア／ストレージ／画面ドライバーの警告・エラーは見当たらない。RAM・SSD・GPUの健全性を保証する検査ではない。
- 再起動後のIntel Platform License Managerサービスのタイムアウト、Firewall設定読取失敗、EdgeUpdateのOnLogonLaunchErrorは記録されているが、発生順序だけで再起動前の原因とは扱わない。
- 過去のBlueScreen記録をReportIdで区別すると、2026-07-07に0x7E／AV_nt!SmFree、2026-10-25に0x1A／0x1a_3453_ANALYSIS_INCONCLUSIVE!unknown_functionがある。同じReportIdの複数イベントを複数クラッシュとして数えない。今回と同一原因とも、RAM故障とも断定しない。
- FsRtlUninitializeOplockという発生箇所だけでWindows本体、Ntfs、Defender、クラウド同期等の特定ドライバーを原因と断定できない。ファイルシステム／フィルタードライバー、カーネルの不具合、事前のメモリ破損等を、スタックと例外コンテキストから切り分ける必要がある。
- 依存インストール中のファイルI/Oと、再起動後のNULファイル／Node読取エラーは作業状況として記録済み。ただしpip、Regex-Pad、PySide6がOSクラッシュを引き起こしたという因果関係や、物理ディスク故障の証明にはならない。

### ミニダンプ解析が止まっている理由

- 指定Pythonによるダンプ本体のread_bytesはPermissionError（アクセス拒否）。Get-Aclもアクセス拒否。
- 対応するWER ReportArchiveのReport.werもアクセス拒否。Applicationログの自動解析情報を代替証拠として使用した。
- WinDbg/CDB/dumpchkはコマンド検索・確認した標準配置・WinDbg Appx登録からは検出できなかった。PC上の全フォルダーを網羅した検索ではない。
- ACL変更、所有権取得、管理者プロセスの起動、外部サービスへのダンプ送信は行っていない。
- !analyze -v、例外レコード／コンテキスト、呼出スタック、クラッシュ時のモジュール版・フィルター関与、ダンプの破損有無はUNVERIFIED。Windowsエラー報告のバケット確認を「ミニダンプ直接解析済み」とは表現しない。

続きのため、利用者がエクスプローラーで元ダンプを次のフォルダーへコピーする必要がある（元ファイルは残す）。Windowsが確認を表示した場合は、その操作を利用者側で行う。既存ACLを緩める必要はない。

コピー元：C:\Windows\Minidump\122626-34078-01.dmp

コピー先：D:\PC\Python\regex_pad_project\install_records\reboot_20261226\dump_inbox\122626-34078-01.dmp

コピーをこちらで読み取れることを確認できたら、Microsoftデバッガーで停止コード・例外アドレス・スタック・モジュールを照合する。ダンプ解析でも根本原因が確定しない場合は、追加ログや診断が必要になる。今回はドライバー削除、Defender停止、Driver Verifier、chkdsk修復、メモリ診断による再起動等は実施していない。

### 記録と検証

- ローカル証拠：install_records/reboot_20261226/ のSystem.json、Application.json、reliability.json、system-inventory.json、system-drivers.json、storage-hardware-history.json、bluescreen-history.json、recent-update-history.json。
- 本文は「脆弱性対策.md」「SCRIPT_STEPS.md」の両方へ同じ内容を追加。既存の依存更新・EXE監査記録と作業前の変更は保持。
- 今回はアプリコード・依存環境・EXEを変更していない。pytest/Ruff/Pyrightの再実行は行わず、記録の一致、既存本文の保持、git diff --checkを確認する。前回1910件PASSを今回の新規実行結果として扱わない。
- 調査状態：ログ解析は実施済み、ミニダンプ直接解析と根本原因特定はBLOCKED／UNVERIFIED。

参考：[Microsoft 0x7E](https://learn.microsoft.com/en-us/windows-hardware/drivers/debugger/bug-check-0x7e--system-thread-exception-not-handled)、[oplock関連API](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/ntifs/nf-ntifs-_fsrtl_advanced_fcb_header-fsrtlinitializeoplock)、[Kernel-Power41](https://learn.microsoft.com/en-us/troubleshoot/windows-client/performance/event-id-41-restart)。

<!-- reboot-investigation-20261226:end -->

<!-- security-refresh-20261226:start -->
## 2026-12-26 依存更新・回帰テスト・EXE再ビルド・再監査の結果

**工程は実施済み。既知脆弱性の全解消・通常GUI受入・公開リリースは未完了。今回のEXEは検証用。**

### 依頼と環境の保全

依頼：現環境を残し、依存更新・互換性確認 → 回帰テスト → EXE再ビルド・再監査を実施し、「脆弱性対策.md」「SCRIPT_STEPS.md」の両方に記録する。

- 正本：D:\PC\Python\regex_pad_project。HEAD d12a2e151bb05e044384c2441e048552ade4b900 に未コミット変更を適用。作業開始前からのSCRIPT_STEPS.md変更を保持。git add / commit / push / リリースは未実施。
- 旧環境：D:\Dev\venvs\venv_txt_edit312（Python3.12.10 / Qt6.11.2）を保持。起動・Qt読み込み、更新前後のpip freeze全件一致、pyvenv.cfgと旧runtime ready.jsonのSHA-256一致を確認。requirements_dev.txtは比較確認後に更新先の版へ変更。全ファイル・ディスク全体の完全性を保証する検査ではない。
- 更新先：D:\Dev\venvs\venv_txt_edit312_security_20261226。Python本体は指定環境と同じ3.12.10。別メジャーへの移行や本体のソースビルドは未実施。
- 新runtime：install_records/security_20261226/runtime-candidate。旧runtime/wordpress-previewと既存の配布EXEを上書きするビルドは行っていない。設定・辞書・復旧データの一括置換も未実施。
- 新EXE：dist/security-20261226/regex-pad/regex-pad.exe。build.ps1の既定Pythonは旧環境のままなので、再現時は下記の明示指定が必要。

### Windows異常再起動と復旧

- Windows起動時刻2026-12-26 13:50:22。Systemイベント1001にバグチェック0x0000007e、例外0xffffffffc0000005。Kernel-Power41 / EventLog6008も確認。
- ダンプ：C:\Windows\Minidump\122626-34078-01.dmp（228352 bytes）。画面が出なくても異常終了の記録がある。原因ドライバー・ハードウェア・依存更新との因果関係は未特定。
- 新環境のPySide6初期化ファイルが6418 bytes全てNULとなっており、最初のpytestはconftest importでFAIL。この試行を回帰テスト成功とは扱わない。
- 全パッケージを --force-reinstall --no-cache-dir で再取得。インストールRECORDのSHA-256と13,629ファイルを照合し不一致0。Qt6.12.1 importとpip checkも成功。その後の検証を正式な結果とした。
- 候補Node.exeでもWinError1392が一度発生。再取得後にNode26.15.1起動・npm監査・WordPress実稼働・配布先とのハッシュ一致を確認。原因確定・ディスク全体検査・OS修復は未実施。
- イベントXML、更新前freeze・ハッシュ、失敗・復旧・最終検証ログはinstall_records/security_20261226/に保持。

### 更新・変更内容

| 対象 | 更新先／同梱確認値 |
|---|---|
| PySide6 / Essentials / Addons / shiboken6 | 6.11.2 → 6.12.1。同梱Qt6Core.dllも6.12.1.0 |
| upstreamで分離されたPdf / WebEngineパッケージ | 各6.12.1.140。上流PySide6依存として取得・固定。新機能追加ではない |
| PyInstaller / hooks | 6.22.3 / 2026.11 |
| 開発依存 | requirements_dev.txtの30件を実環境の版へ固定。全freezeはnew-freeze.txt |
| Playground | 3.1.60 → 3.1.72 |
| Node | 旧runtime24.22.1 → 新runtime26.15.1。公式SHA-256照合を伴う取得 |
| WordPress | 旧runtime7.1.3 → 新runtime7.2。ZIP内版・実起動を確認 |
| PHP.wasm | 実行結果PHP_VERSION=8.3.37。後述の修正待ち |
| Python / OpenSSL | 3.12.10 / 3.0.16のまま。残課題 |

build.ps1に -PythonExecutable / -WordPressRuntimeDirectory を追加。specはREGEXPAD_WORDPRESS_RUNTIME_ROOTで同じruntimeを選び、環境変数はビルド後に復元する。省略時の既定動作を保持。Node公式一覧のプレリリース表記で整数変換が失敗する問題を修正し、安定LTSだけを選択。アプリ側最低Node版は検証した26.15.1へ引き上げた。

変更：requirements_dev.txt、build.ps1、regex-pad.spec、preview/wordpress_runtime.py、tests/test_wordpress_preview.py、tests/test_pyinstaller_spec.py、docs/HOW_TO_USE.md、docs_jp/HOW_TO_USE_jp.md、THIRD_PARTY_NOTICES.md、本書ともう一方の記録ファイル。監査用スクリプト・ログはgitignoredのinstall_records以下。脆弱性対策.mdも従来どおりローカル管理。

### 検証結果

| 検証 | 状態・証拠 |
|---|---|
| 旧環境の関連pytest | PASS：62件（初期変更の確認） |
| 更新先・最終ソースの全pytest | PASS：1910件、51.74秒（final-full-pytest.log） |
| 更新先の関連pytest | PASS：63件（Node最低版・specのruntime指定を含む） |
| Pyright | PASS：0 errors / 0 warnings（final-pyright.log） |
| 変更PythonファイルのRuff | PASS（changed-ruff.log） |
| Ruff全体（生成記録install_recordsを除外） | FAIL：7件。既存UTC表記指摘6件、editor/tag_insert.pyの未使用E501 noqa1件。無関係なコードの一括修正は未実施 |
| pip check | PASS：依存不整合0 |
| pip-audit更新先実環境 | PASS：58パッケージ、既知脆弱性0、skipped0 |
| pip-audit固定requirements_dev.txt | PASS：30パッケージ、既知脆弱性0、skipped0。推移依存は実環境監査で別確認 |
| npm audit | PASS：更新先lockのproduction依存0件。Node/PHP/WordPress本体の全CVEを保証しない |
| Bandit（git追跡アプリPython162ファイル） | 要個別評価：111指摘（HIGH1 / MEDIUM11 / LOW99）。確定脆弱性111件という意味ではない。B324はfile_backup_manager.py:59のパス識別用SHA-1、MEDIUMはURL読み込み11件。詳細bandit-app-source.json |
| WordPress実稼働（取得先・配布先） | PASS：7.2起動、動的ブロック/CSS、本文、ループバック限定、HTTP書込拒否、停止、runtime非改変（bundled-wordpress-check.log） |
| EXEビルド | PASS：PyInstaller、build.ps1のリソース・文書コピー、Qt DLL読み込み検査成功 |
| 配布runtimeのSHA-256 | PASS：監査元233ファイルと全件一致。不一致0 |
| PIL混入確認 | PASS：EXEのPYZ内にPILモジュールなし。旧環境のPillow検出数を新EXEへ転記していない |
| EXE起動簡易確認 | Qt offscreenで5秒後のプロセス生存を確認。WM_CLOSEで終了できず、検証プロセスを強制終了（終了値1）。正常終了・通常GUIのPASSとは扱わない |
| Windows通常GUI・IME・実利用の受入 | UNVERIFIED |
| git diff --check | PASS |

ビルド再現コマンド（正本で実行）：

    & .\build.ps1 -PythonExecutable 'D:\Dev\venvs\venv_txt_edit312_security_20261226\Scripts\python.exe' -WordPressRuntimeDirectory 'D:\PC\Python\regex_pad_project\install_records\security_20261226\runtime-candidate' -DistSubdirectory security-20261226

本作業では新規配布先へビルドした。同じ配布先を再利用する場合は、その中の利用者データの有無を先に確認する。

EXE SHA-256：cc00e0351785f7eba6d3d74c61da268b8720625bc1ca4b11ff313140ce27cf7e。EXE本体の識別用で、フォルダー全体の無欠陥性を示すものではない。DLL版一覧はbundled-dll-versions.json、runtime照合はbundle-audit-summary.json、ソース状態はsource-state.jsonを参照。

### 未解消事項と再評価条件

- **Python本体**：3.12.10のまま。公式3.12.16はセキュリティリリースだがソースのみでWindowsインストーラーはない。Python/OpenSSL/Expatを別工程で更新・検証する必要がある。pip-audit0件と本体の安全性は別。[Python公式](https://www.python.org/downloads/release/python-31216/)
- **Qt**：6.12.1で一部修正は取り込まれたが、CVE-2026-124650は6.12.1まで対象。6.12.2または正式バックポートを入手・検証するまで未完了。実アプリでの到達可能性は未評価。[Qt公式](https://www.qt.io/blog/security-advisory-cve-2026-124650-qt)
- **PHP.wasm**：実測8.3.37。公式8.3.38は2026-12-17のセキュリティ更新。最新取得Playground3.1.72のWASMも古く、当該WASMのバックポート有無・全修正適用は未確認。上流対応版を入手後、実PHP版・互換性・配布物を再検証する。CGI/FPM等の指摘がそのままWASMへ該当するとも断定しない。[PHP公式](https://www.php.net/ChangeLog-8.php#8.3.38)
- **Node**：26.15.1を実測・要求。公式JSON.parse修正情報と照合済み。将来の修正は継続確認が必要。[Node公式](https://nodejs.org/en/blog/vulnerability/december-2026-json-parse-vulnerability)
- RP-01テーマプレビューの外部通信/ナビゲーション、RP-03正規表現処理制限、RP-05リンク検査制限等の未チェック項目は、この依存更新だけで完了としない。Bandit個別評価、Ruff全体、通常GUI受入、PCクラッシュ原因調査も残る。
- 旧環境は保全目的で残しており、そこに残るPillow等の検出事項を修正済みとはしていない。新EXEを含め「既知脆弱性はすべて解消」とは結論しない。

<!-- security-refresh-20261226:end -->

今後の開発方針、実装状況、残作業、確認結果はこのファイルに記録する。利用者向けの操作手順は [日本語ガイド](docs_jp/HOW_TO_USE_jp.md) と [英語ガイド](docs/HOW_TO_USE.md) を参照。最終整理は2026-12-05。

## 開発・検証の方針

- 正本は `D:\PC\Python\regex_pad_project`。検証には `D:\Dev\venvs\venv_txt_edit312\Scripts\python.exe` を使う。作業ツリーからの反映手順は `AGENTS.md` に従う。
- PySide6のイベント駆動を基本とする。入力・検索・WordPressプレビュー・プリセット検証に待機タイマーを追加しない。経過時間で動くバックアップは例外とする。調査の詳細は [イベント駆動化の報告](docs_jp/EVENT_DRIVEN_REFACTOR_REPORT.md) を参照。
- 機能が予定の実装範囲に達したら、[README.md](README.md)、[README_jp.md](README_jp.md)、[英語ガイド](docs/HOW_TO_USE.md)、[日本語ガイド](docs_jp/HOW_TO_USE_jp.md) を同じ作業で更新する。公開バージョンと公開日は、配布内容を確認したリリースに合わせる。
- Pythonの自動テスト（Qtオフスクリーンを含む）、Windows実機での操作、配布EXEでの操作、実サイトのGutenbergでの結果を区別して記録する。

## 次に進める項目

Unicode文字情報と、予定していたコアブロックチェック・修復の機能は実装済み。続く優先順は下表のとおり。コアブロック修復の実機・EXE・実サイト確認は「性能検証と受け入れ確認」に記載する。

| 優先順 | 項目                         | 現在の範囲                                                                                                                                     | 残る実装                                                                                             |
| ------ | ---------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------- |
| 3      | タブ別編集モードと多言語辞書 | タブ単位の自動判定・手動指定を実装。色付け、挿入辞書、既存の文法チェックをモードに応じて切り替え、JavaScriptの基本色付けと挿入辞書を追加した。 | JavaScriptの文法診断、TypeScript以降のモード、言語辞書の汎用読み込み。Windows実機と配布EXEでの確認。 |
| 4      | 矩形編集                     | 通常の選択範囲から同じ列を切り出す「矩形としてコピー」がある。                                                                                 | マウスやキーでの矩形選択と強調表示、その選択からのコピー、行ごとに同じ列へ挿入する矩形貼り付け。     |

### タブ別編集モードと多言語辞書の実装方針

手順1〜3は2026-11-29に実装。JavaScriptの文法診断と手順4が次の段階。

1. **モードを文書タブ単位で管理する。** 既定の「自動」は拡張子から判定する。最初はWordPress、HTML、CSS、プレーンテキストを扱う。ステータスバーに現在のモードを表示し、未保存文書や拡張子と内容が異なる場合は手動で指定できるようにする。「名前を付けて保存」で拡張子が変わった場合は自動のタブだけ判定し直す。手動指定の保存範囲は、まず開いているタブの寿命に合わせる。
2. **切り替え先を一本化する。** タブのモードで、参照する基準辞書、優先する挿入メニューとユーザー辞書、構文の色付け、手動・保存時の文法チェックを選ぶ。WordPress原稿の既存機能、検索対象のタブ固定、本文・Undo履歴・保存形式を維持する。モードを変えたときは以前のモードの色付けや診断を解除し、対象タブだけを更新する。
3. **JavaScriptを最初の追加言語にする。** `dictionaries/standards/standard_javascript.json` の雛形に、主要なキーワード・リテラルを追加し、`.js`・`.mjs`・`.cjs` をJavaScriptモードにつなぐ。キーワード・文字列・コメント・数値から色付けを始める。辞書は字句の分類を持ち、実際の色はユーザーの表示設定に持たせる。文字列やコメントの中の単語がキーワード色にならないこと、複数行コメントや文字列をまたぐ編集で再描画が正しく進むことを確認する。言語別の文法診断は色付けとは別段階で追加する。
4. **TypeScriptと辞書プラグインは段階的に追加する。** `standard_textscript.json` はTextScriptの雛形で、TypeScriptの入口は未実装。TypeScript用の言語IDと拡張子を用意し、JavaScript共通項目を再利用する。JSX・TSXの色付けは対応範囲を決めてから有効にする。辞書プラグインのメタデータに言語ID・拡張子・表示グループを持たせ、既存の `label_key` / `hint_key`、CSS辞書、ユーザー辞書を引き続き読める形式にする。本格的なプラグイン管理画面は読み込みとメニュー連携の安定後に検討する。

### 矩形編集の実装方針

- 既存の「矩形としてコピー」から着手し、マウス・キーボードで矩形を直接選択して強調表示する。選んだ列を保持したままコピーできるようにし、通常の範囲選択でも今までの矩形コピーを使えるようにする。
- 矩形貼り付けは、貼り付け先の開始列を基準にクリップボードの各行を対応する文書行へ挿入する。対象行が短い場合の補い方、文末を越えた場合の行追加、タブ・全角・絵文字・折り返しの列判定を仕様化する。貼り付け全体は1回のUndoで戻せるようにし、通常の貼り付けとは操作を分ける。

### コアブロックの診断と修復の拡張

- 表・リスト・見出しは、安定した保存例と片側だけを変更した例を揃え、ブロックコメントのJSONと保存HTMLの `class`・`style` の対応を確かめてから規則を追加する。診断には規則ID、重大度、ブロック開始行、対象箇所、根拠を持たせる。
- Groupの余白・境界線とParagraphの境界線幅は、確認済みのCSS宣言から不足しているJSONキーを補う。ButtonのリンクとAccordionの開閉ボタンは、保存例に対応する一意の子要素に絞る。確認済みの空の `style` は削除候補にする。既存値の競合では、対応の裏付けがある場合にJSONとHTMLのどちらへ合わせるか、片方だけ選べるようにする。
- モードレス表示で、本文やタブが変わると古い候補を無効にする。元タブで再チェックすると最新の候補が出る。適用直前に元タブ・リビジョン・原文を照合し、適用後は候補を再計算する。根拠レベルと確認用の候補を表示し、開いたままの日英切り替えに対応する。
- HTML構文やブロック境界の破損はError。明示されたJSONに対応するHTMLの不足や、CSSの値の空欄・単位抜け・書式不正はWarningとして扱う。記事ごとに変わる色と下線は、装飾の選択を理由に診断しない。Gutenbergのシリアライズ不一致を確定する場合は対象環境の再生成結果を根拠とする。
- 既存Linterは診断専用。修復は根拠と変更前後を専用画面に表示し、利用者が選んだ箇所だけを1回のUndoで戻せる形で適用する。候補の生成・比較で本文が変わらないこと、別タブや更新済み文書への誤適用を防げること、正常例を誤判定しないことを確認する。
- 現在の対象外はGutenbergの `save()` 全体の再実装、テーマ・プラグイン固有の検証、メディアIDの自動生成。設計の詳細は ソースリポジトリの `CORE_BLOCK_CHECK_IMPLEMENTATION_PLAN.md` を参照。

### 性能検証と受け入れ確認

- 大量置換の変更通知回数、WordPressプレビューの反復開閉、終了時のワーカーとプロセスを検証する。`preview/wordpress_preview.py` の停止経路にある `wait()` / `waitForFinished()` がGUIを止めるか計測する。
- 分割されたWordPressコメントや文書をまたぐHTML構造は、手動・保存時の全文チェックで扱う。局所対応を広げる場合は、ブロックの誤結合を防ぐ再現例を揃える。
- Windows実機と現行ソースからビルドしたEXEで、長文入力、検索・置換と開閉、Unicode文字情報、コアブロック修復の操作を確認する。コアブロック修復後の保存・再読込・再編集は実サイトのGutenbergでも確認する。
- 検討候補として、色見本の `#RGB`・8桁HEX・`rgb()`・`rgba()`、文字色と背景色の組み合わせ、お気に入り配色の保存がある。文法チェック画面のError絞り込み、同種警告の折りたたみ、日本語校正も候補とする。

## 現在の実装と確認状況

### 2026-12-24 検査ログ確認・配布テストの補助関数読み込み修正

- **依頼・確認対象**：利用者から提示されたBandit・pytest実行ログを確認。ログのpytestは1,814件成功・4件失敗で、4件とも `NameError: name '_is_marker_data_path' is not defined` だった。
- **実装済み**：`tests/test_build_packaging.py` の `json_selector()` が `.spec` から `_project_json_datas()` だけを抽出し、その依存先の `_is_marker_data_path()` を読み込んでいなかった。テスト側で両方の定義を読み込むよう修正した。アプリ本体・`.spec`・`build.ps1` は変更していない。利用者による `requirements_dev.txt` の更新・ステージ状態は保持した。
- **検証済み**：正本 `D:/PC/Python/regex_pad_project` と指定の `venv_txt_edit312` で、配布関連pytest 22件成功。Qtオフスクリーンの全体pytestは **1,818件成功（47.62秒）**。変更したテストファイルのRuff・Pyright、`git diff --check` も成功した。
- **未解決（全体Ruff）**：今回未変更の `dialogs/frame_design_dialog.py` と `editor/text_editor.py` のI001、`editor/tag_insert.py` のRUF100（未使用のE501 noqa）、計3件が残る。今回のテスト補助関数修正とは分けて記録する。
- **監査結果・未対応**：利用者が保存した `%TEMP%/regex_pad_bandit.json` は解析エラー0件、High 1件・Medium 13件・Low 573件だった。全587件中476件は `.depricated` 配下。現行コードのHighは `fileio/file_backup_manager.py:59` のB324（バックアップ保存先名の識別用SHA1）、Mediumには `preview/` 配下のURL読み込みのB310が含まれる。これらの用途・入力経路の精査と対処は未実施であり、Banditの指摘を解消済みとは扱わない。今回Bandit自体は再実行していない。
- **未検証・未実施**：今回のWindows実画面での手動GUI操作、EXE再ビルド・配布確認、WordPress実サイトでの確認、コミット・公開は行っていない。

### 2026-12-05 Ver.1.8.0ソース版の表・枠組み・目次・Markdownビュワー

- **表**：WordPress HTMLモードの右クリック「段落分割」に、Markdown表全体または既存の `wp:table` ブロック全体を選択して装飾付き `wp:html` 表へ変換する項目を追加。従来のWordPress表ブロック変換は残した。変更：`main.py`、`editor/wordpress_markdown_converter.py`、日英リソース、関連テスト。
- **枠組み**：段落分割からの枠組み挿入で、選択範囲内と枠外に残る本文の `<br>`・`<br><br>` を保持。WordPressの従来のコードブロック処理は保持。変更：`editor/paragraph_splitter.py`、関連テスト。
- **目次**：WordPress用の自動生成目次を枠付きカスタムHTMLにし、各リンク行の `span` の `padding-left` で階層を表現。`markdown_dict.json` の手動挿入用目次枠も `ol` / `li` を使わない形式へ変更。見出しの既存ID利用とWordPress見出し `anchor` の同期は継続。変更：`editor/toc_builder.py`、辞書、関連テスト。
- **Markdownビュワー**：「表示」メニューのWordPressプレビュー項目の下に、独立した読み取り専用ウインドウを追加。`.md` / `.markdown` またはMarkdown編集モードの現在のタブから、保存前の内容を手動で再描画する。表に対応し、保存済みファイルの相対画像を元ファイルのフォルダーから解決。リンクの移動と入力ごとの自動更新はしない。変更：`dialogs/markdown_viewer_dialog.py`、`main.py`、日英リソース、`tests/test_markdown_viewer.py`。
- **検証済み**：Cドライブ作業コピー `C:\workspace\regex_pad_table_frame_work` でQtオフスクリーンの全pytest **1,194件成功・4件スキップ**。Markdownビュワーの見出し・表の描画、未保存内容の手動更新、枠組み・表・目次の関連テストを含む。ビュワー関連PythonのRuffも成功。
- **未確認**：Dドライブ正本での統合後のテストとWindows実画面での長文操作、配布EXEのBuild・起動、WordPress実サイトでのカスタムHTML表・目次の保存と再表示。カスタムHTMLの表示はサイトのテーマ・権限・CSSにも影響される。公開済みタグやリリースを1.8.0と見なさない。
- 日英のルートREADME・readme、日英操作ガイド、`md_to_txt/README.md`、`dictionaries/README.md`、本記録、`release_notes_draft.md` をソース版1.8.0として更新。`dist` 内の配布文書は未更新。

### 2026-12-03 Build前の1.7.0説明書と実装範囲

- **実装済み（ソース）**：見出し一覧、空行指定による目次生成、掲載項目の選択、全体階層方式と見出し別の手動階層、背景・文字・リンク配色、新規IDの連番／見出し名方式、既存IDの優先、`href`・`id`・WordPress `anchor` の一括挿入と1回のUndo。追跡ウインドウでは元文書の編集、HTML要素単位でのコード欄から文書全体のQt簡易描画へのスクロール追随、右クリックのタグ挿入、色見本と変更、即時再描画、ID・href参照数・anchor不一致の表示を実装。
- **未実装**：既存のRegex-Pad目次の再生成、Markdownへの直接目次挿入、追跡ウインドウ内のWordPress本格描画との同期、描画要素のクリックからコード位置への逆追跡、全リンク先の網羅的な検査。Qt簡易描画はGutenberg保存後の見た目と同一ではない。
- **未検証**：Windows実画面の長文記事での操作・応答性、配布EXEのBuildと起動、WordPress実サイトでの保存・再表示とリンク動作、WordPressプレビュー停止時の応答性と子プロセス残存。既存のQtオフスクリーン全体テストは1,179件成功・4件スキップ、Pyright成功。全体Ruffの `main.py` import整列（I001）は未解決。
- 日英の `README.md`、`README_jp.md` とBuild同梱用 `readme.txt`、`readme_jp.txt` を1.7.0ソース版として更新。実際のBuild・公開・タグ作成・公開日の確認は未実施。`dist` 内の旧説明書は変更していない。

### 2026-12-03 見出し・コード・簡易描画の追跡ウインドウ

- 見出しパネルからHTML/WordPress HTML用の独立ウインドウを開き、見出し選択で元文書と共有するコード欄へ移動する。コード欄の先頭に見えるHTML要素に文書全体のQt簡易描画を追随させ、入力・Undo/Redoを即時反映する。コード欄で元エディターのタグ挿入メニューと色見本を使用できる。見出しのID、`href`参照数、WordPress見出しの`anchor`と不一致も表示する。タブ切替・終了時にはウインドウを閉じ、共有文書との接続を解除する。
- 変更：`dialogs/heading_trace_dialog.py`、`dialogs/heading_outline_dock.py`、`main.py`、日英表示文言と操作ガイド、`tests/test_heading_trace_dialog.py`。前回の目次ウインドウ変更と既存の未コミット変更は保持した。
- 正本でpytest **1,182件成功・4件スキップ**、変更した追跡関連PythonファイルのPyright 0件・Ruff・`git diff --check` を確認した。元文書の編集・Undo/Redo・文書全体の即時簡易描画・要素ごとのスクロール追随・色見本・右クリックからの挿入・タブ切替時の接続解除・IDとanchorの不一致表示をQtオフスクリーンで検証。配布EXEでの実画面操作は未確認。
- **制約**：Qt簡易描画はWordPressテーマの描画やGutenberg保存後の完全再現ではない。WordPress本格プレビューとの画面内同期、クリックした描画要素からコードへの逆追跡、一般のリンク先の網羅的検査は後続段階。実機画面・配布EXE・実サイトは未確認。

### 2026-12-03 目次ウインドウの配色・ID方式・手動階層

- 掲載見出しごとの階層（1～6）を指定するモード、新規IDの連番／見出し名方式、背景・文字・リンクの配色と解除を追加。既存IDは方式に関係なく優先し、見出し名の重複には連番を付ける。プレビューへ即時反映し、確定前は本文を変更しない。
- 変更：`dialogs/toc_dialog.py`、`editor/toc_builder.py`、`resources/app_text_ja.json`、`resources/app_text_en.json`、`tests/test_toc_builder.py`、日英操作ガイド、`SCRIPT_STEPS.md`。作業前から存在したこのファイルの未コミット変更は保持。
- 正本 `D:\PC\Python\regex_pad_project` で pytest **1,176件成功・4件スキップ**、Pyright 0件、変更したPythonファイルのRuff成功、`git diff --check` 成功。全体Ruffのみ、今回未変更の `main.py` のimport整列（I001）で失敗。
- **未確認**：Windows実画面での配色選択と長文の操作感、配布EXE、WordPress実サイトでの保存・再表示。見出し名由来IDはUnicode文字を保持する。既存目次の再生成は引き続き未実装。

### 2026-12-02 目次生成（見出しパネルの次段階）

- `Heading` に元ソースの開始・終了位置と既存 `id` を追加。見出しパネルの「目次を作成...」から、WordPress HTMLまたはHTMLで掲載項目・階層を選び、生成するHTMLと見出しごとのリンク先IDを確認してから挿入する。先頭H1は既定では掲載しない。目次作成の起動にはエディター上の空行指定を必須とし、その空行へ挿入する。WordPressブロックの内側の空行は拒否する。
- 既存の `id` を優先し、WordPress見出しブロックではHTMLの `id` とブロックコメントの `anchor` を一致させる。未使用の `toc-1` などを割り当て、重複ID、既存IDとanchorの不一致、既存目次、挿入可能なWordPressブロック境界がない場合は挿入を拒否する。タブ・文書が確認中に変更された場合も古い計画を適用しない。
- 変更範囲を末尾から一つの `QTextCursor` 編集ブロックで適用し、Undo/Redoを一操作にする。Markdownでの目次挿入、既存目次の再生成、WordPress実サイトでのシリアライズ確認は今回の対象外。実機GUIと配布EXEは未確認。
- 正本で全pytest 1,167件成功・4件スキップ、Ruff、Pyright、`git diff --check` に合格。Qtオフスクリーンで選択項目、HTMLエスケープ、WordPressのid/anchor、日本語を含む既存IDの再利用、重複拒否、文書変更時の拒否、Undo/Redo、生成結果の既存Linterを確認した。属性の引用符内に `>` がある見出しは安全のため挿入を拒否する。

#### 2026-12-02 追加実装と残作業

- **実装済み**：目次ダイアログを開くごとに現在の本文から見出しを先頭順に解析し、ダイアログ内では `tuple(headings)` に順序を保った控えを取る。元のリストを変更しても確認中の見出しとリンク先IDがずれないことをテストした。
- **実装済み**：エディターの空行にカーソルを置いたときだけ目次作成ダイアログを開く。文字のある行や複数行にまたがる選択は拒否し、指定した空行の先頭に目次を挿入する。WordPressブロック内の空行にも挿入しない。操作案内と日英のガイドを更新した。
- **実装済み**：`collections.abc.Callable` の表記は維持した。Pylintで一時的に出ていた `editor` 配下の読み込みエラーに対し、プロジェクト直下を検索対象に加える `.pylintrc` を用意した。対象ファイルのPylint読み込みエラーチェック、Ruff、目次関連15件のテストを確認した。
- **確認結果**：空行指定の変更後、正本の全pytest **1,170件成功・4件スキップ**、Ruff、`git diff --check` を確認した。Pylintの全警告を解消したという意味ではない。新しい配布EXEのビルドとWindows実画面での操作は未実施。
- **残作業（受け入れ確認）**：長文のwp_htmlをWindows実画面で操作し、空行の指定、見出しの選択、挿入位置、Undo/Redo、WordPress実サイトでのGutenberg保存・再表示を確認する。配布EXEでの動作も確認する。WordPressプレビュー終了時の停止時間と画面の応答性、子プロセスの残存も実測する。
- **残作業（後続機能）**：Markdownへの直接挿入、既存目次の再生成、目次項目ごとの手動階層設定、見出しと内部プレビューの同期は未実装。これらは現在のwp_html変換後に目次を挿入する操作には必須ではない。

### 2026-12-02 見出し一覧（第1段階）

- 章番号が混在する原稿では、番号のない同レベルの見出しを直前の `2-1.` などの子にせず、親見出しと同じ階層に戻す。自動階層は見出しタグの基準レベルを文書から求め、番号のない一段下のタグは子として扱う。章番号モードは番号のない見出しを親階層に置く。Markdownとwp_htmlの混在例で回帰確認する。

- 表示メニューから左・右に移動可能な見出しドックを開閉できる。現在のタブのMarkdown ATX見出し、HTML・WordPress HTMLのh1〜h6を表示し、クリックで元の行に移動する。同じh2の章番号 `2-1.` などは「自動階層／章番号」で入れ子になり、「見出しレベル」にも切り替えられる。コードフェンス、HTMLコメント、script/style内は抽出しない。
- タブ・編集モードの切り替え、改行や見出しの編集で一覧を更新する。通常の本文1文字入力では全文を再解析せず、Qtカーソルで後続の位置を追跡する。曖昧なHTML編集後は「見出しを再解析」で最新の一覧を取得できる。表示と行移動は本文・変更状態を更新しない。
- 見出しデータは `editor/heading_outline.py` に分離した。目次・IDの一括生成、ID整合性検査、プレビューとの連動は後続段階。実機画面と配布EXEは未確認。
- 正本の全pytest 1,155件成功・4件スキップ、Ruff、Pyright、`git diff --check` を確認。Qtオフスクリーンで見出し解析、タブ切替、行ジャンプ、本文編集後の追従、章番号の有無が混在するMarkdownとwp_htmlを検証した。

### タブ別編集モードとJavaScript辞書

- ステータスバーからタブごとに自動判定・手動指定を選べる。自動判定では拡張子を参照し、未保存の新規タブはWordPress HTMLで開く。「名前を付けて保存」で拡張子が変わると判定し直す。手動指定はタブを開いている間保持する。
- WordPress、HTML、CSS、Markdownでは各モードに対応する挿入辞書と既存の文法チェックを使う。JavaScriptでは基本の色付けと挿入辞書を使う。ユーザーはプリセットエディターから既存の辞書と同じ手順でJavaScriptの挿入辞書を編集できる。
- JavaScriptの基本色付けはキーワード・リテラル・文字列・コメント・数値を対象とする。テンプレートリテラル内の式や正規表現リテラルの専用色付けと、文法診断は未実装。
- 2026-11-29に本体で全pytest 1,109件、Ruff、Pyrightを確認。Qtオフスクリーンテストでタブ間の独立性、自動判定、別名保存、Undo、ユーザー辞書の反映を確認した。Windows実機での目視操作と配布EXEの確認は今後行う。

### Ver.1.4.0とソースの確認状況

- 利用者がVer.1.4.0としてビルドしたEXEは、2026-11-28 16:18の `dist/regex-pad_Ver.1.4.0` にある。同梱リソースにコアブロック修復の再チェックと不正な16進カラーの警告があることを確認した。実働試験は利用者が翌日に予定している。
- その後のCSS辞書・挿入項目の拡張、右クリックの用途別メニューと「ユーザー追加」、ヘルプ参考表の分類は正本ソースに反映済み。確認した上記のEXEにはこれらの辞書・分類用リソースが入っていない。次回ビルド後に、ユーザー追加項目の挿入、CSSの文法チェック、参考表の分類選択を実機で確認する。

### 検索・置換とイベント駆動化

- 検索窓を開いた時点の `TextEditor` を対象に保持する。別タブに切り替えても検索・置換・プレビューの対象は元タブのまま。元タブを閉じると検索窓を閉じ、結果と内部参照を破棄する。別の文書を対象にする場合は、そのタブから開き直す。
- 検索・置換の成功後は、古い結果のマーカー、プレビューとジャンプ先、古い選択範囲の内部参照を消す。前後検索では今回の一致箇所を中央付近に表示し、現在一致色でマークする。本文編集や検索窓の閉鎖で現在のマーカーも消す。範囲を指定し直す場合は新しい範囲を選ぶか「選択範囲参照をリセット」を使う。
- 検索窓の閉じ直しでも、検索・除外・置換の入力とチェック状態を保持する。選択文字列で検索欄を上書きせず、クリアボタンか利用者の文字削除で空にする。検索文字列の消去、プレビュー元タブの閉鎖ではプレビューとジャンプ先を消す。50回の開閉後も接続が重複しないことを自動テストで確認した。
- `QTextDocument.contentsChange` で単純検索の既存マーカー、文字数を局所更新する。複雑な条件で本文を編集した場合は古いマーカーを消す。明示的な置換プレビューは1回の本文取得で行番号を求める。不可視文字の描画は表示範囲のUTF-16位置を使う。手動と保存時の全文診断は維持する。
- 2026-11-29に、文法診断を手動の「文法チェック」と、設定で有効にした保存前チェックに限定した。通常・低負荷モードとも、本文の編集で前回の診断結果と赤帯を消す。編集中の自動診断は2026-11-24のコミット `1812e0f` で追加され、Ver.1.2.1のEXEにも含まれていた。
- 本体で全pytest 1,112件、Ruff、Pyright、`git diff --check` を確認。Qtオフスクリーンで、両モードのスペーサー編集、手動・保存前チェックでの赤帯表示、編集後の消去を確認した。修正後のEXEは未ビルド。
- 2026-11-29に、通常モードでWordPress開始コメント・HTML開始タグを指したときだけ、局所診断の結果を吹き出しに表示する機能を追加した。ホバーヒント設定を使用し、低負荷モードでは診断を省く。JSONの引用符・型の記述例、確認済みのJSONとHTMLの不一致、`style` 属性の引用符・CSS値を扱う。取得する本文はマウス位置の前後各4,096 UTF-16単位まで。
- 本体で全pytest 1,120件、Ruff、Pyright、`git diff --check` が成功。Qtオフスクリーンでホバーイベント、吹き出しの表示、本文・赤帯への非干渉、低負荷モードでの診断停止を確認。Windows実機でのマウス操作と配布EXEは未確認。
- 2026-11-28の検索中央表示・マーカーの確認はQtオフスクリーン。正本の全体pytestは1,071件成功。実機と当該変更を含むEXEでの操作確認が残る。

### 検索・置換プリセット

- 「検索 > 検索/置換プリセット」から、新規・呼び出しと実行・編集・削除を行う。JSONをXMLライクな編集画面で確認し、実行プレビューによる確認後に文書へ反映する。プリセットのドラッグ並べ替えと定義全体のUndo/Redo、文書への変更を1回のUndoで戻す経路は実装済み。
- 検索画面から条件を取り込むと、開いているプリセットの末尾に手順を追加する。編集画面を開いていない場合は新規の定義を開始する。範囲の指定は実行時の選択・表示範囲に適用し、定義の有効・無効設定はチェックボックスで編集する。
- Markdownの専用手順は、直近の番号付き見出しに合わせて行頭の項目番号を `## 3-1.` などへ変換する。チェック中は検索・除外・置換の入力欄を無効にする。形式1・2のJSONも引き続き読める。
- 個人プリセットの既定の保存先は `macro/preset_json_files/`。配布EXEでは個人プリセットを内部リソースへ同梱しない。正規表現はPython標準の `re` を使用し、日英ヘルプに検索・置換それぞれの基本・応用と対応する例を掲載する。

### 辞書・ショートカット・保存

- プリセットエディターからHTML、Markdown、WordPress、段落・ショートカット定型文の各挿入辞書を編集できる。検証済みの変更をユーザー辞書へ保存し、Linter基準辞書とstandardsは編集対象から外す。
- Ctrl+Uの `<u style="">…</u>` などの固定挿入テンプレートは `dictionaries/paragraph_insert_dict.json` に置く。設定のショートカット一覧から変更可能なキーと定型文を編集できる。Windowsの標準キーや固定の基本操作は変更不可。設定はアプリ横の `shortcutkey_ref.json` に保存する。
- 保存済みファイルのフルパスはタイトルバーに表示できる。未保存ファイルの保存名候補には最初の行を使う。保存ダイアログの「ファイルの種類」で選んだ拡張子を、拡張子のない名前に補う。新規保存時はMarkdown（.md）が初期選択で、「すべてのファイル」では拡張子を補わない。バックアップ間隔の設定と複数タブの復元に対応済み。
- 2026-11-29に本体で全pytest 1,114件、Ruff、Pyright、`git diff --check` を確認。Qtオフスクリーンで拡張子補完と補完後の名前での上書き確認を検証した。実機での操作と配布EXEは未確認。

### CSS辞書と挿入項目

- 同梱のCSS基準辞書に余白・論理サイズ・Grid・文字の折り返しなど42プロパティを追加した。右クリックの「CSS挿入」には行間・文字間隔・Grid・影など16項目を追加した。
- プリセットエディターの「挿入辞書を編集」から、挿入項目用の `css_insert_dict.json` とLinter追記用の `css_reference_extension.json` を編集できる。保存後は現在のウインドウに反映する。追記の検査は `.css`、HTMLの `style` 属性、`<style>` 内に共通。優先順位は同梱の基準規則を先とする。
- 正本で全体pytest 1,087件、Ruff、Pyright、`git diff --check` が成功。編集した辞書の反映と、不正な定義で保存済みの辞書を上書きしないことを確認した。EXEの再ビルドと実機操作は未確認。
- 右クリックの「CSS挿入」を文字関連・色関連・余白と間隔・枠線と装飾・配置とサイズに整理した。独自の辞書項目は「ユーザー追加」に表示し、分類がなかった旧ユーザー辞書でも標準項目を照合して分類する。色見本の操作、既存辞書の表示、追加項目の挿入を自動テストで確認した。全体pytest 1,087件、Ruff、Pyright、`git diff --check` が成功。EXEは未ビルド。

### HTML・CSS・WordPress参考表

- ヘルプの参考表を用途別に整理し、各タブの「分類」で絞り込めるようにした。「すべての分類」で全表を表示できる。分類の選択はタブの切替と日英切替で保持する。
- 同梱スキーマのHTMLタグ32件、CSSプロパティ144件、WordPressブロック23件が日英とも全表示に含まれることを確認した。全体pytest 1,088件、Ruff、Pyright、`git diff --check` が成功。EXEは未ビルド。

### Unicode文字情報

- 「表示 > Unicode文字情報」で、選択範囲の先頭、カーソル位置、文末なら直前の1コードポイントについて、コードポイント、Unicode名、カテゴリ、NFKC結果を読み取り専用で表示する。
- 2026-11-27に、文末の結合記号を正しいコードポイントとして取得するよう修正した。補助平面の絵文字、改行、改行しない空白、空文書、メニューからの表示と選択保持を自動テストで確認した。実機・当該修正を含む配布EXEでの表示確認が残る。

### Gutenbergの診断とコアブロック修復

- Linterはブロックの種類と明示されたJSONから必要なHTMLタグ・クラス・CSSを確認する。HTML側に追加した装飾、色・下線の選択、内側の独自の文字サイズは許容する。下線の互換性警告とビジュアル編集上の注意は廃止した。タグの閉じ忘れや対応違いは構文Error。CSSの `color:`・`background-color:` の空欄、16進カラーコードの書式不正、`font-size` の単位抜けはWarning。
- 見出し後半を段落へ移したとき、編集時の索引に古い赤帯が残る事象を修正した。同じ編集内の終了コメントと残っている開始コメントを照合し、後続の同種ブロックの終了コメントを流用しない。Undoと明示的な全文チェックでも索引を同期する。
- 「検索 > コアブロックチェック・修復」で、不足している `h3`〜`h6` の `level`、確認済みのJSON・クラス・CSS・子要素属性、Groupの空の `style` を扱う。候補は未選択で開き、根拠と変更前後を表示する。候補生成は構造を確認できるブロックに限る。
- 2026-11-29。保存例に基づく見出しレベル、文字サイズのクラス、Groupの余白・境界線、ParagraphとButtonリンクの境界線幅の競合は二方向から選べる。短縮形・重複・未検証値など安全に決められない場合は参考表示にする。「保存例で確認済み」「参考・適用不可」「未対応・適用不可」と根拠資料を表示する。アプリの言語を切り替えても、開いている修復画面の選択・プレビュー・再チェック状態を保持する。正本で全体pytest 1,097件、Ruff、Pyright、`git diff --check` が成功した。実機・配布EXE・実サイトでの確認は未実施。
- 元タブ・文書リビジョン・原文と変更範囲を確認し、選択した範囲だけを一括適用する。重複範囲の拒否と1回のUndo、誤適用防止をQtのオフスクリーンテストで確認した。Gutenbergの実際の `parse` / `serialize` による診断差分と、修復後の実サイトでの保存・再編集は未確認。
- 2026-11-28の拡張は、正本で全体pytest 1,083件、Ruff、Pyright、`git diff --check` が成功した。正常な保存例と属性の片側を変更した例、競合する指定の保持、本文編集・タブ切り替え後の無効化、再チェック、1回のUndo、適用後に新しく成立する候補の表示を確認した。Windows実機操作とEXEは未確認。
- 2026-11-28。投稿済み原稿で色・下線に対する警告が多かったため、整合診断をブロックの種類と明示されたJSONからHTMLを確認する方向に絞った。既知の見出しやButtonの必須タグ、`color:`・`background-color:` の空欄、単位抜け、16進カラーの桁数・文字を確認した。正常な色と下線、HTML側の追加指定、URL内の `#` を許容することをテストした。日英READMEと使用ガイドを更新し、正本で全体pytest 1,086件、Ruff、Pyright、`git diff --check` が成功した。投稿先の原稿と配布EXEは今回の検証対象に含めていない。

### インライン色見本と配布

- オプションで有効にすると、CSS値の6桁HEXに色見本を表示する。対応するCSSファイル、HTMLの `<style>`、改行をまたぐタグの `style` 属性、グラデーションを含む。クリックして色を選び、適用すると照合した1箇所だけを書き換える。文書には表示用の四角形を含めず、1回のUndoで戻せる。設計と後続候補は ソースリポジトリの `INLINE_COLOR_PREVIEW_INSTRUCTIONS.md` を参照。
- 2026-11-27の修正版EXEで、確認用HTMLの色見本3箇所の描画、グラデーション内1箇所だけへの適用、1回のUndoをWindows画面で確認した。同梱漏れはなく、起動時の通知接続順序と複数行のタグ・CSS検出を修正した。
- 配布には `build.ps1` と `regex-pad.spec` を使う。ホスト側のQt関連DLL混入を防ぎ、ビルド後に同梱Qtを読み込んで検証する。再ビルド時は配布先の設定・ショートカット・辞書・プリセットと復元・バックアップデータを保全する。個人用JSONを同梱リソースから除外し、配布フォルダーを一式で扱う。

## 保守・検証記録

- 2026-11-28のDocstring整備では、Git管理下のPython 177ファイルを確認し、165ファイルを更新した。日本語の説明を1,682件追加し、英語436件を翻訳した。対象の2,413箇所すべてに日本語のDocstringがあることを確認した。
- 同日の正本検証は、全体pytest 1,071件成功、RuffとPyrightは指摘なし、`git diff --check` 成功。Qtの自動テストはオフスクリーンで実行した。
- 開発計画と作業記録を本書へ統合し、日英の案内と配布文書の参照先を更新した。正本の全体pytestは1,071件成功。Ruff、Pyright、PowerShell構文、`git diff --check` は指摘なし。配布文書のコピー処理を一時フォルダーで実行し、本書のSHA-256一致を確認した。EXEの再ビルドは未実施。
- 2026-11-28。既定の配布版を起動したままの再ビルドで、PyInstallerが `qgif.dll` の削除を拒否されて停止した。`build.ps1` は開始時と既存配布先の置換直前に、対象フォルダーの `regex-pad.exe` と `module_cleaner.exe` が実行中かを確認する。別フォルダーから起動したプロセスは対象に含めない。失敗時の退避先からプリセット3件と自動保存50件を復元し、SHA-256の一致を確認した。既存の自動保存1件と退避先は保持した。PowerShell構文と稼働中・空き・別の配布先の分岐を確認し、関連pytest 11件が成功した。EXEの再ビルドは未実施。
- 未保存セッションの自動バックアップ履歴を50件から10件に変更した。新しいスナップショットの保存が成功した時点で、履歴用のファイルだけを新しい順に10件残す。最新復元データは別に保持する。日英README・使用ガイドを更新した。既存の50件からの整理を回帰テストで確認し、本文の独立した50操作のUndoとRedoをQtオフスクリーンで確認した。全体pytest 1,072件、Ruff、Pyright、`git diff --check` が成功。既存配布先の履歴および失敗時の一時退避は今回直接変更していない。EXEの再ビルドは未実施。

### 2026-12-02 プロジェクト全体の点検

- 検索・置換は、一致した部分文字列を単独で再検索していたため、先読み・後読みを含むパターンでプレビューや置換方法ごとに結果が分かれた。元の検索範囲と一致位置で展開するように変更し、先読み付き見出し、後読みのキャプチャ、除外条件、複数一致の行を検証した。ゼロ幅一致のプレビューと全置換を一致させ、未定義の名前付きグループと範囲を超える正規表現を診断に変換した。
- 保存は書き込み可能なことを確認してから既存ファイルをバックアップし、本文を置き換える。変換失敗やバックアップの部分書き込みで対象ファイルや前回のバックアップを壊さないことを検証した。失敗時は編集中の内容と文字コードを維持する。
- 設定、配色、復元データ、文法チェックのキャッシュ、辞書・ブロックJSONについて、解析できない入力を既定値・同梱ファイル・診断結果で扱う経路を補った。Qtのタイマーに渡せない値を設定読み込み時に除く。
- 保存済みファイルごとに最新の上書き前コピーを1件残す既存仕様に合わせ、効いていなかった保持数・日数を設定画面から外した。設定ファイル内の既存値は互換性のため保持し、日英READMEと使用ガイドを更新した。
- 計画項目を実コードと照合した。矩形編集は矩形としてのコピーまで。JavaScript文法診断、TypeScript以降、言語辞書の汎用読み込みは引き続き開発項目。WordPressプレビューの停止経路に同期の待機が残るため、実機での停止時間と終了処理の確認が必要。
- 正本でQtオフスクリーンの全pytest 1,139件、Ruff、Pyright、`git diff --check`、`build.ps1` のPowerShell構文検査に合格。Git管理下のPython 182ファイルをコンパイルし、JSON 30ファイルの構文と重複キーを確認した。今回の修正を含む配布EXE、Windowsでの手操作、実サイトでの保存・再編集は未検証。

### 2026-12-02 記事の編集方針

- 添付資料にある6役割の配色、5種類の枠、役割マーカーとスペーサー、3種類の記事構成、投稿前10項目、有効化項目をMarkdown挿入辞書に登録した。枠の色は対応する配色を使い、枠線はその役割の文字色に合わせた。既存のユーザー辞書は同名項目を優先し、不足する編集方針の項目だけを同梱辞書から補う。
- F7は有効化コメントのあるMarkdown・WordPress HTMLなどで、H3見出し、既定色の組み合わせ、Markdownでの役割マーカーの閉じ忘れや未定義名を参考情報として表示する。通常の文法エラーの診断と保存確認を継続する。役割の判断・公開前チェックリストの各項目は利用者が確認する。
- WordPress HTMLを対象に開いた検索・置換ダイアログで、同じ辞書の配色・枠を置換欄に呼び出せる。正規表現では一致全体の参照を使う。既存のプレビューとプリセット保存を利用できる。役割マーカーの自動展開はwp-convの変換工程で行う。Regex Padでのスペーサー検索は `^@@@[ \t]*$` のように独立行を指定する。
- 正本の全pytest 1,143件、Ruff、Pyright、`git diff --check` に合格。Qtオフスクリーンで、WordPress HTMLのF7での参考表示と、辞書から置換欄へ読み込み実行する経路を確認した。Windows実機、配布EXE、実サイトの表示や保存・再編集は未確認。

### 2026-12-02 WordPressプレビュー停止の非同期化

- `WordPressPreview.stop()` から準備スレッドの `wait(25000)`、書き出しスレッドの `wait(12000)`、ブリッジの `waitForFinished(3000)` と追加の `waitForFinished(3000)` を除いた。中止フラグと終了コマンドを送信し、3秒後も応答しないブリッジだけ単発の監視タイマーで強制終了する。通常の編集を周期走査するタイマーではない。
- `finished` 通知で全ワーカーとブリッジの終了を確認してから停止完了とする。ウィンドウを閉じる操作は停止完了まで保留し、簡易プレビューのスナップショットはブリッジ終了後にブラウザーへ渡す。停止中の再表示は最新の原稿だけを予約する。
- Qtオフスクリーンの遅延子プロセス（終了まで約0.3秒）と、停止後さらに約0.2秒かかる模擬ワーカーで、停止呼出しが各0.15秒未満に戻り、イベントが処理され、終了後に閉じることを確認した。これは実際のWordPress/PHPの停止時間の測定値ではない。
- 正本の全pytest 1,148件成功・4件スキップ、Ruff、Pyright、`git diff --check` に合格。実際のWordPress実行環境、Windowsの画面操作、配布EXEでの停止時間と終了時の子プロセス残存は未検証。配布EXEの再ビルドは未実施。

### 2026-12-02 Markdownマーカーと段落分割のキー操作

- Markdown挿入の `@@@` 系を専用の「@@@マーカー」カテゴリにまとめ、単独の `@@@END` を追加。変換側が使う文字列は既存のマーカー表記に合わせた。
- 段落分割の7項目に `Ctrl+Shift+F1`〜`F7` を割り当てた。既存のキーを優先し、競合した項目も設定一覧から別のキーを選べる。本文の段落分割と変換は、絵文字などを含む場合のQtのカーソル位置を、処理前後に本文の位置へ換算する。
- 正本の全pytest 1,146件、Ruff、Pyright、`git diff --check` が成功。QtでMarkdownのコンテキストメニュー、マーカーの挿入、キーでの段落分割・Undo、既存キーとの競合を確認した。
- Regex Padの辞書から取り出したマーカーをwp-convに渡し、6種類の枠、25pxのスペーサー、アンカー付き目次、コードブロック内のマーカーの保持を確認した。記事タイトルを除き、H2から変換したテストではwp-convの本文文法エラーなし。配布EXEとWordPress実サイトは未確認。

## リリース履歴

2026-11-29にGitの履歴、保存済みのビルドと同梱リソース、旧作業記録を照合した。
Ver.1.0.0の公開タグは `RegexPad_v1.0.0` と `V1.0.0` で、同じコミットを指す。
Ver.1.1.0はUnicode正規化を追加したコミットと当時のREADMEを参照した。Ver.1.2.0は旧作業記録、Ver.1.2.1〜1.6.0は `dist` に残るビルドと当時の変更履歴を参照した。
今後はバージョンを付けたビルドの主な追加・変更を、日英READMEの履歴とこの欄に追記する。公開日は公開時に確認して記録する。

| バージョン                     | 主な追加・変更                                                                                                                                                                                                                |
| ------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Ver.1.0.0                      | First Release.                                                                                                                                                                                                                |
| Ver.1.1.0                      | 検索・置換にUnicode正規化を追加。一致箇所をNFKCなどで変換できるようにしました。                                                                                                                                               |
| Ver.1.2.0                      | 多段検索・置換プリセット、JSON編集、実行プレビューを追加。ユーザー挿入辞書の編集、ショートカットキーと定型文の設定にも対応しました。                                                                                          |
| Ver.1.2.1                      | 入力とスクロールの応答を改善。検索マーカーと、編集中のWordPressブロックの診断を編集に応じて更新するようにしました。                                                                                                           |
| Ver.1.2.2                      | 検索・置換の対象をダイアログを開いたファイルに固定し、現在の一致箇所をマーカー付きで画面中央付近に表示。タイトルバーにフルパスを表示する設定も追加しました。                                                                  |
| Ver.1.3.0                      | Unicode文字情報、クリックして色を変更できるインライン色見本、コアブロックチェック・修復画面を追加。Undo／Redoは50操作を維持し、未保存セッションのバックアップ履歴を10件に変更しました。                                       |
| Ver.1.4.0                      | コアブロックの修復候補を拡充し、画面内の再チェックと適用後の候補更新を追加。WordPressのJSONとHTMLの整合チェックを見直し、CSSの値や単位の不足、不正な16進カラーを警告するようにしました。                                      |
| Ver.1.5.0                      | タブ別編集モード、JavaScriptの基本色付けと挿入辞書、保存形式の選択と拡張子の自動補完を追加。CSS辞書を拡張し、挿入メニューと参考表を用途別に整理。コアブロック修復では修復方向の選択と根拠の表示に対応しました。               |
| Ver.1.6.0                      | WordPressブロックのJSON、JSONとHTMLの整合、インラインCSSにホバー文法ヒントを追加しました。低負荷モードではホバー診断を省き、赤帯は手動の文法チェックと有効にした保存前チェックで表示します。                                  |
| Ver.1.6.1                      | 編集方針チェック、記事の定型文、wp-convで展開できるMarkdownマーカーの挿入メニュー、WordPress HTMLの置換用テンプレート、段落分割のショートカットを追加。正規表現の置換・プレビューと、保存・復元の失敗時の処理を修正しました。 |
| Ver.1.7.0（ソース版・Build前） | 見出し一覧と設定可能な目次・アンカー挿入、元文書と同期するコード欄・Qt簡易描画の追跡画面を追加。配布EXEと実サイトでの受け入れ確認は未実施。                                                                                   |

- Ver.1.6.0の日英READMEと同梱テキスト版を更新し、既存の `dist/regex-pad_Ver.1.6.0` に反映した。公開日と対応する公開タグは、公開時に確認して記録する。
- 2026-12-02。次回ビルド用のプロジェクト直下の日英READMEと同梱テキスト版をVer.1.6.1にそろえた。日英の操作ガイドにwp-conv連携とタイトル欄の手順を追記した。


## 2026-12-07 CSV・TSV・SSVのMarkdown表整形／表変換のカスタムHTML化

- 「段落分割」の区切り線直下にCSV・TSV・SSV → Markdown表の入口を追加。CSV、TSV、セミコロン、1個以上／2個以上の空白区切りに対応。
- 表とMarkdownの確認画面、先頭行の見出し指定、SSVの余剰項目を最後の列へまとめる指定を追加。引用符、引用符内改行、空欄、BOM、行末の違いを扱い、列数不一致と不正な引用符は適用前に通知する。
- 選択範囲のみを1回のUndo単位で置換。キャンセルは本文・選択・変更状態・Undo履歴を保持し、対象文書が変わった場合は適用を中止する。新たな依存・周期タイマーは追加していない。
- 利用者の追加依頼により「表変換」アクションを既存の装飾付きカスタムHTML変換へ接続。wp:htmlを出力する。別の一括WordPressブロック変換メニューは変更していない。
- 変更: main.py、editor/delimited_table.py、dialogs/delimited_table_dialog.py、日英の表示辞書、追加テスト2本、既存メニューテスト2本、README_jp.md、docs_jp/DELIMITED_TABLE.md、release_notes_draft.md、本記録。
- PASS: 指定Python D:/Dev/venvs/venv_txt_edit312/Scripts/python.exeでC:/workspace/regex_pad_table_20261207を検証。全pytestは1,227 passed / 4 skipped（31.23秒）。Qtはoffscreen。Ruff全体チェックは合格。追加した変換・ダイアログ・テストのPyrightは0 errors（--pythonpathで指定環境を明示）。
- FAIL（既存）: 全体Pyrightはdialogs/markdown_viewer_dialog.py:38のrenderとQWidget.renderの型不一致が1件。該当ファイルは元プロジェクトとSHA-256が一致し、今回変更していない。初回の環境自動検出では依存を見つけられず、--pythonpath指定でこの1件に切り分けた。
- 初回の全体pytest失敗は、作業コピーに未追跡の既存テスト資料（tests/fixturesとDELET_ITEMS_LIST.md）を含めていなかったため。それらを元プロジェクトから読み取り専用でコピーした後、全体テストが上記の結果になった。資料そのものは変更・配布しない。
- UNVERIFIED: D:/PC/Python/regex_pad_projectへの直接反映は書き込み権限の制限で未実施。差し替えパッケージに変更前SHA-256の照合、バックアップ、変更後SHA-256の確認を行う適用スクリプトを含める。適用スクリプトの実行は利用者側で行う。
- UNVERIFIED: 元プロジェクト反映後の再検証、Windows実画面での操作、配布EXEの再ビルドと動作確認、WordPress実サイトの表示。コミット・ビルドは実施していない。

- PASS: 適用スクリプトをC:/workspace/regex_pad_table_apply_test_20261207に対して検証。バックアップ、13ファイルのコピーとSHA-256照合、再実行時の変更なしを確認。D側には実行していない。

---

# 新規追記事項

## 次期開発計画：Ver.1.9.0（仮）

- 計画策定日：2026年12月7日
- 現行バージョン：Ver.1.8.1
- 開発状態：第1〜第10段階のソース実装・共通化検討・自動回帰テスト・文書更新を完了。実機・EXE・実サイトの受け入れ確認と第11段階の正式リリースは未完了。
- 開発テーマ：リンク作成・管理・検査機能の拡充

### 1. 開発目的

WordPressのビジュアルエディターへの依存を減らし、Regex-Pad上でリンクの作成、編集、属性設定、接続確認を完結できる環境を構築する。

### 2. 開発項目

- [x] 外部リンク作成機能（ソース・自動テスト）
- [x] 内部リンク作成機能（ソース・自動テスト）
- [x] 外部リンク属性の一括付与機能（ソース・自動テスト）
- [x] 自サイトのドメイン設定機能（ソース・自動テスト）
- [x] リンク管理ウインドウ（ソース・自動テスト。リンク切れ結果は第6段階）
- [x] リンク切れ検査機能（手動・非同期。ローカルHTTP・模擬応答で検証）
- [x] Linterのリンク属性検査拡張（オフライン・自動修正なし）
- [x] 既存の目次・アンカー生成機能の回帰テスト（自動テスト。実サイトは未検証）
- [x] wp-convとのリンク判定処理の共通化検討（契約例・役割分担を記録。wp-conv側への採用は別作業）
- [x] 独立したwp-conv EXEの参照先登録・明示起動（ユーザーの追加提案。実EXEの起動は未検証）
- [x] 日英README・リンク操作ガイド・リリースノートの開発ソース向け更新

### 3. リンク作成仕様

#### 外部リンク

```html
<a href="" target="_blank" rel="noopener noreferrer"></a>
```

#### 内部リンク

```html
<a href=""></a>
```

#### ページ内アンカーリンク

```html
<a href="#"></a>
```

### 4. 外部リンク属性の一括付与

- 自サイトのドメインを設定可能とする。
- URLの解析には、Python標準ライブラリのurllib.parseの使用を検討する。
- 自サイトのURL、相対パス、ページ内アンカーは処理対象外とする。
- mailto、telなどの特殊リンクは処理対象外とする。
- 既存のtarget属性を無条件に上書きしない。
- 既存のrel属性の設定値を保持する。
- 属性の重複挿入を防止する。
- リンク文字列および既存のHTML装飾を保持する。

### 5. リンク管理ウインドウ

- 文書内のリンク一覧表示
- リンクの種類別分類
- href属性の表示・編集
- target属性の表示・編集
- rel属性の表示・編集
- リンク先のブラウザー表示
- メインエディターの該当行へのジャンプ
- 外部リンク属性の一括付与
- リンク切れ検査結果の表示

### 6. リンク切れ検査

- [ ] HTTPステータスコードの取得
- [ ] リダイレクト先URLの取得
- [ ] タイムアウト処理
- [ ] 検査キャンセル機能
- [ ] 同一URLへの重複アクセス防止
- [ ] 非同期処理によるGUIの応答性維持

ネットワーク通信は、通常のLinter処理から完全に分離する。

リンク切れ検査はユーザーによる手動実行を原則とし、入力イベントやタイマーによる常時検査は行わない。

### 7. Linterの拡張

| 検査項目                         | 判定             |
| -------------------------------- | ---------------- |
| target属性の重複                 | エラー           |
| rel属性の重複                    | エラー           |
| 外部リンクのtarget未設定         | 設定に応じた警告 |
| 外部リンクのnoopener未設定       | 情報通知         |
| ページ内リンクへの_blank指定     | 警告             |
| ページ内アンカーの参照先ID不存在 | 警告             |

HTMLの文法違反と、Regex-Pad独自の推奨設定に関する警告を区別する。

### 8. 既存機能の保護

- 目次作成機能は原則変更しない。
- アンカー・ID一括生成機能は原則変更しない。
- 新規リンク管理機能は既存機能から独立させる。
- WordPressブロックの構造を破壊しない。
- 既存のイベント駆動型Linterの動作を維持する。
- 検索・置換機能への影響を確認する。
- エディターの応答速度を低下させない。

### 9. wp-convとの連携

リンク判定処理の共通モジュール化を検討する。

wp-convは変換時のリンク判定・属性付与を担当し、Regex-Padは編集時のリンク作成・属性管理・検査を担当する。

両ソフト間でリンクの分類基準が異ならないようにする。

### 10. 推奨実装順序

1. リンク判定コアモジュール
2. 自サイトのドメイン設定
3. 外部・内部リンク作成機能
4. 外部リンク属性の一括付与
5. リンク管理ウインドウ
6. 非同期リンク切れ検査
7. Linterの拡張
8. wp-convとの共通化検討
9. 既存機能の回帰テスト
10. README・リリースノートの更新
11. Ver.1.9.0正式リリース

### 11. 第1段階の実装・検証記録（2026-12-08）

- **第1段階はソース実装済み**。上記計画は作業開始時点で記録されていたため重複追加せず、この結果を追記した。Ver.1.9.0の全機能完成・正式リリースを意味しない。
- 作業場所は正本 `D:\PC\Python\regex_pad_project`。AGENTS.md、既存コード、設定管理、git状態を確認し、Dへの直接書き込みに成功した。C側の差し替えファイル・Apply-Update.ps1は不要だった。
- 作業開始時の追跡対象の未コミット変更は `SCRIPT_STEPS.md` のみ。既存の計画・表整形などを保持し、今回の記録は末尾へ追記した。
- 追加：`links/__init__.py`、`links/classifier.py`、`tests/test_link_classifier.py`。変更：本ファイル。既存の目次・アンカー生成、Linter、GUI、設定保存、HTML/Markdown変換処理は変更していない。アプリのバージョン表記も変更していない。

#### 分類コアの仕様

`classify_link(href, policy=None)` は入力文字列を保持する不変の `LinkClassification` を返す。Qt・GUI・ファイル・ネットワークへの依存、本文の書き換え、HTML抽出・エンティティ展開、URLの修復や基準URLからの解決は行わない。呼び出し側はHTML属性を抽出し、必要なエンティティ展開を一度だけ行って渡す。

| 分類     | 対象・例                                                                                                             |
| -------- | -------------------------------------------------------------------------------------------------------------------- |
| external | 自サイト設定に一致しないHTTP(S) URL、`//other.test/path`                                                             |
| internal | 自サイト設定に一致するHTTP(S) URL、スキーム省略URL                                                                   |
| page     | `#heading`、`#`。参照先IDの存在は検査しない                                                                          |
| relative | `/article`、`../article`、`article.html`、`?q=value`。基準URL不明なのでinternalに変換しない                          |
| special  | `mailto:`、`tel:`、`ftp:`、`file:`、`javascript:`、`data:`、その他のスキーム                                         |
| empty    | 空文字列のみ。空白だけの入力はinvalid                                                                                |
| invalid  | 空白・制御文字・不可視制御文字、バックスラッシュ、不正なパーセント表記、ホスト欠落、資格情報、不正ホスト・ポートなど |

- 自サイト設定の受け口は `SiteDomainPolicy(domains=(...), include_subdomains=False)`。ドメインにはホスト名のみを指定し、URL全体・ポート・パス・資格情報・ワイルドカードは拒否する。不正設定はValueErrorで通知し、黙って無視しない。
- 大文字小文字、末尾のドット1個、標準ライブラリで往復可能なIDNA表記、IPv4/IPv6を正規化して照合する。HTTP/HTTPSとポートの違いは自サイト判定に使用しない。`www`を含むサブドメインは既定で別ホスト。明示登録または `include_subdomains=True` で含める。ドメイン境界を確認し、`notexample.com` や `example.com.evil.test` を誤って内部扱いしない。IPアドレスは完全一致のみ。
- ドメイン未設定のHTTP(S) URLはexternalになる。この結果だけを根拠に属性を自動付与しない。後続の一括付与機能では自サイト設定とプレビュー確認を前提にする。
- 安全側に倒す範囲：資格情報付きHTTP(S)、ポート0・空ポート、曖昧な数値ホスト、IPv6ゾーンID、IPvFuture、Windowsドライブ風の1文字スキームをinvalidにする。IDNA 2003で `ß` → `ss` のように別表記へ不可逆変換されるUnicodeホストも拒否する。
- 制約：完全なRFC/ブラウザー互換URL検証器ではない。specialは各プロトコルの構文・実行安全性を保証せず、`javascript:` / `data:` を含むため自動で開く根拠にしない。リンク切れ、リダイレクト、到達性、アンカー存在、HTMLのbase要素の影響は検査しない。新規依存・ポーリング・タイマーは追加していない。

#### 正本での検証結果

指定インタープリター `D:\Dev\venvs\venv_txt_edit312\Scripts\python.exe` を使用。

- **PASS**：`-m pytest tests/test_link_classifier.py -q` — 103件成功（0.89秒）。7分類、ドメイン境界、サブドメイン設定、IDNA、IP、壊れたURL、不正設定、入力保持、不変性を確認。
- **PASS**：`QT_QPA_PLATFORM=offscreen` で `-m pytest tests -q` — 1,334件成功（29.10秒）。既存の目次・検索置換・Linter・変換・GUI自動テストを含む。Windows実画面での操作確認とは区別する。
- **PASS**：`-m ruff check .`、`-m pyright`（0 errors / 0 warnings）、`git diff --check`。
- **FAIL（初回のルート全体探索）**：`-m pytest -q` — 1,408件成功・5件失敗（56.94秒、最終の追加境界テスト前）。既存の `table-update-backup-20261207-072105-796/tests` まで探索され、旧メニュー期待値が2件、枠の余白設定の期待値が3件失敗した。バックアップは変更・削除せず、現在の `tests` を明示した上記の全件成功と区別する。
- **PASS**：正本の追加3ファイルのSHA-256を採取。別作業ツリーからの転送はしていないため、転送元との一致照合は対象外。
- **UNVERIFIED**：Windows実画面、配布EXE、WordPress実サイト、新機能のGUI経由利用、wp-convとの共通化、性能測定。コミット・ビルド・パッケージ・リリースは実施していない。

#### 次段階（第2段階）の計画

1. `EditorSettings` / `SettingsManager` に `link_site_domains`（文字列一覧、既定は空）と `link_include_subdomains`（既定false）を追加する。ローカルJSON保存と既存設定の読み書きを維持し、欠落キーは既定値、不正値はユーザーに分かる形で扱う。
2. 設定読み込み後に `SiteDomainPolicy` を構築する薄い接続層を設け、設定UIでホスト名の例・完全一致・サブドメインの選択を明示する。コアには設定ファイルやQtを持ち込まない。既存の設定更新処理で新フィールドが失われないことも確認する。
3. 保存・再読み込み・旧設定の互換性、不正ドメイン、設定変更後の分類をテストする。実装前に対象の設定画面と変更ファイルを再確認する。
4. 外部・内部リンク作成と属性一括付与は第3段階以降。一括付与は既存target/rel・子要素を保持し、確認プレビューとUndoを設計する。ネットワーク検査は別の手動・非同期機能として後続段階で扱う。

### 12. 第2〜第5段階の実装・検証記録（2026-12-08）

ユーザーの第5段階まで進める指示を受け、正本 `D:\PC\Python\regex_pad_project` に直接反映した。第1段階の分類仕様を利用し、既存の目次・アンカー生成、Linter、HTML/Markdown変換の実装は変更していない。アプリのバージョン表記、ビルド設定、配布EXEも変更していない。

#### 第2段階：自サイトドメイン設定

- 新設した「リンク」メニューの「自サイトのドメイン設定…」から、1行1ホストとサブドメインを含めるかどうかを指定する。`https://`・パス・ポートは受け付けない。HTTP/HTTPSとポートを区別しないこと、wwwを既定で別ホストとすることを画面に明記した。
- `EditorSettings` / `SettingsManager` に `link_site_domains`、`link_include_subdomains`、不正設定を保持して通知する `link_settings_error` を追加。既存のローカルJSON・一時ファイル経由の置き換え保存を使用する。旧設定のキー欠落は空リスト・falseで扱う。
- 不正なドメインは黙って有効扱いにせず、リンク操作を止めて設定修正を促す。通常の設定保存を挟んでも診断状態を保持する。設定保存に失敗した場合はメモリー上の設定を元に戻して通知する。通常のオプション画面を確定してもリンク設定は保持する。

#### 第3段階：外部・内部・ページ内・相対リンクの作成

- HTML / WordPress HTMLモードで「リンクを作成…」を開き、選択中のプレーンテキストまたはカーソル位置に対し、URL・リンク文字列・生成コードを確認して適用する。本文は確認中・キャンセル時に変更しない。
- 分類コアで外部と判定したHTTP(S)リンクには `target="_blank" rel="noopener noreferrer"` を付ける。内部・ページ内・相対リンクには外部属性を付けない。属性とリンク文字列をHTMLエスケープする。ドメイン未設定のHTTP(S)は外部扱いになることを画面に表示する。
- タグ・属性・コメント・既存リンク・raw text要素内、タグや改行をまたぐ選択、文字参照の途中への挿入を拒否する。特殊スキームの新規作成は今回の対象外。

#### 第4段階：外部リンク属性の一括付与

- 自サイトドメインを登録した後、「外部リンク属性の一括付与…」で変更前後の開始タグと件数を確認して適用する。
- 内部・相対・ページ内・特殊・空・不正リンクは変更しない。既存targetは空文字・名前付きターゲットも含めて保持し、存在しない場合だけ `_blank` を追加する。既存relの値を保持し、不足するnoopener / noreferrerのみを追加する。トークンは大文字小文字を無視して重複を防ぐ。再適用は変更なしとなる。
- `HTMLParser` と原文の属性範囲を使い、対象のa開始タグだけを変更する。周囲のWordPressコメント、リンク文字列、strong等の子要素、無関係の属性、非対象の開始タグは再生成しない。
- 属性重複、入れ子のa、閉じ忘れ、自己終了a等の曖昧なリンクは一覧に残して変更対象から除外し、除外件数を表示する。HTML全体の修復やブラウザーのDOM構築の完全再現は行わない。

#### 第5段階：リンク管理ウインドウ

- 「リンク管理…」で行番号・リンク文字列・7分類・href・target・rel・編集可否を一覧表示する。選択したリンクのhref/target/relを編集し、「編集を確認」→「適用」で確定する。リンク内部の装飾は保持する。同じURLが複数あっても、選んだ開始タグだけを変更する。
- 元文書の該当位置へ移動、手動再読み込み、同じ画面内での外部属性一括付与プレビューに対応する。画面は元文書に紐づくモーダルダイアログ。自動再解析・ポーリング・新規タイマーは設けない。
- 「ブラウザーで開く」は利用者の明示操作のみ。分類済みのHTTP(S) URLに限定し、`//host` はHTTPSで開く。相対・ページ内URLは信頼できる基準URLがないため開かない。特殊・不正URLも開かない。自動テストではブラウザー起動を模擬し、実際の通信はしていない。
- 特殊スキームや空・不正URLは一覧表示できるが、編集確定にはHTTP(S)・ページ内・相対URLへの修正を必要とする。リンク切れ結果の取得・表示は第6段階に残す。

#### 全操作に共通する保護

- 確認開始時のエディター、文書オブジェクト、revision、原文を保持し、適用前に再検証する。元文書の切り替え・編集・Undo等で古くなった対象は適用しない。読み取り専用エディターへの適用も拒否する。
- Python文字位置からQtのUTF-16位置へ変換して、絵文字を含む文書でも対象を取り違えない。複数リンクの適用は後方から1回の編集トランザクションで行い、1回のUndo/Redoで元/変更後を復元する。
- 画面の入力や確認プレビューだけでは本文・変更状態・Undo履歴を変えない。閉じたリンク画面はdeleteLaterで解放し、繰り返し開いても親ウインドウに残さない。

#### 変更ファイル

- 新規：`links/html_links.py`、`dialogs/link_document_session.py`、`dialogs/link_dialogs.py`、`dialogs/link_controller.py`、`tests/test_link_features.py`。
- 更新：`settings/settings_manager.py`、`main.py`（11行の追加によるメニュー・設定保存・言語切替の接続）、`resources/app_text_ja.json`、`resources/app_text_en.json`、本ファイル。
- 第1段階の未コミットファイルと既存のユーザー追記を保持した。編集前バックアップ・SHA-256一覧は作業用一時フォルダー `C:\Users\cam_f\AppData\Local\Temp\regexpad_links_stage2_5_kis9b2ek` に作成した。正本へ直接反映したため別作業ツリーからの転送・Apply-Update.ps1は不要。

#### 正本での最終検証

指定Python `D:\Dev\venvs\venv_txt_edit312\Scripts\python.exe` を使用。Qtを含むテストは `QT_QPA_PLATFORM=offscreen` で実行した。

- **PASS**：`-m pytest tests/test_link_features.py tests/test_link_classifier.py tests/test_settings_manager.py -q` — 158件成功（1.32秒）。今回追加した第2〜第5段階のテストは47件。
- **PASS**：`-m pytest tests -q` — 1,381件成功（29.53秒）。既存の目次・アンカー、検索置換、Linter、GUI、変換の自動回帰テストを含む。旧バックアップ内のテストは実行対象に含めていない。
- **PASS**：全体 `-m ruff check .`、全体 `-m pyright`（0 errors / 0 warnings）、`git diff --check`。Gitのmain.py改行正規化の注意表示はあるが、差分の空白エラーはない。
- **PASS**：設定の往復保存、旧設定互換、不正設定と診断状態の保存、保存失敗時の旧設定保持、通常のオプション画面からの保存後のリンク設定保持。
- **PASS**：属性・WordPressコメント・子要素の保持、二重適用時の変更なし、重複URLの第2出現のみの編集、曖昧なタグの除外、特殊リンクの除外、挿入位置の検証。
- **PASS**：UTF-16位置対応、1回のUndo/Redo、古いプレビューの拒否、読み取り専用の保護、キャンセル時の本文・変更状態・Undo履歴保持、繰り返し閉じたダイアログの解放。
- **PASS（限定）**：新画面をオフスクリーン描画してレイアウトを確認。既定フォントではグリフが出なかったため、確認用プロセスのみMeiryoを明示読み込みして日本語表示を確認した。アプリ側のフォント設定は変更していない。
- **PASS**：実利用の `config.json` は作業前のSHA-256と一致。既存のユーザー設定を変更していない。前回までの作業記録を保持し、計画欄の今回完了した項目だけを更新した。
- **UNVERIFIED**：Windows実画面での操作、IME、非標準DPI、長文の実記事での応答性・メモリー推移、配布EXE、WordPress実サイトでの保存・表示、実ブラウザー起動。オフスクリーン自動テストや描画確認を実機受け入れ完了とはしない。
- コミット・ビルド・パッケージ・リリースは実施していない。ユーザー担当のままとする。

#### 次段階

第6段階は手動実行の非同期リンク切れ検査。タイムアウト、キャンセル、重複アクセス抑制、リダイレクト、通信先の扱いを先に設計し、入力イベントや通常のLinterから分離する。その後に第7段階のLinter拡張、第8段階のwp-conv共通化検討へ進む。第5段階までの実機・EXE・実サイトでの受け入れ確認も別途残る。

### 13. 第6〜第10段階の実装・検証記録（2026-12-08）

ユーザーの第10段階まで進める指示と、独立したwp-conv EXEの参照先を設定に登録する追加提案に対応した。正本 `D:\PC\Python\regex_pad_project` に直接反映。作業開始時は `4af0063`（第1〜第5段階のコミット）でgit状態はクリーンだった。コミット・ブランチ操作・ビルド・配布・公開は実施していない。

#### 変更前の確認・保全

- AGENTS.md、SCRIPT_STEPS.md、既存リンク実装・設定・Linter・READMEを確認。Linter改修方針の本文非変更・既存実装維持・構文と推奨の区別・根本原因優先に従い、既存の `search/html_typo_lint.py` を書き換えずに独立した診断モジュールを接続した。
- 指定Pythonによる変更前の現行 `tests` 全体は **PASS：1,381件（34.91秒）**。Ruff・Pyright（0 errors / 0 warnings）・基準JSONの読み込みもPASSだった。旧バックアップ内のテストは対象に含めない。
- 作業前ファイルとSHA-256一覧を `C:\Users\cam_f\AppData\Local\Temp\regexpad_links_stage6_10_cgd0k390` に保全した。Dへ直接書き込めたため、差し替え用Apply-Update.ps1や別作業ツリーからの転送は不要。

#### 第6段階：手動・非同期リンク切れ検査

- リンク管理画面に「リンク切れを検査」「検査を中止」、要求上限秒数、進捗、HTTP結果と最終URLの列を追加。転送経路・詳細は結果列のツールチップから確認できる。
- Qt Networkのイベント駆動APIで1要求ずつ実行する。ネットワーク用の単発タイマーは要求ごとの絶対期限専用で、文書の定期走査や編集イベントからの起動には使用しない。PySide6内の既存モジュールと標準ライブラリを使い、新規依存は追加していない。
- HTTP(S)とスキーム省略URLを対象とし、スキーム省略はHTTPS。ホスト・既定ポート・フラグメントを正規化して初期要求の重複をまとめ、同じ対象の全行へ結果を反映する。クエリー違いは分け、相対URLの基準URLは推測しない。曖昧なaタグ・特殊・空・不正URLは除外する。
- HEADで開始し、405/501の場合だけRange付きGETへ切り替えてヘッダー取得後に中止する。既定10秒、UIで1〜60秒の要求期限、最大5回の転送、ループ検出、中止・閉じる・再読み込みによる送信停止に対応。HTTPSからHTTP、資格情報付きURL、非HTTP(S)への転送は追跡しない。
- Cookie・HTTP認証の自動再利用は行わず、TLS検証を無効化しない。内部・ローカルのHTTP(S)も利用者の手動検査対象となる。検査はURLへの要求のみで、記事本文は送信しない。
- 2xx、HTTPエラー、401/403/429の制限状態、通信/TLS/DNSエラー、タイムアウト、中止、転送停止理由を区別する。到達性の瞬間的な結果であり、内容やリンク先アンカーの正しさを保証せず、制限状態をリンク切れと断定しない。
- 本文・変更状態・Undo履歴を変えない。結果を受け取る前に元文書の同一性・revision・原文を確認し、古い結果は破棄する。通常の文法チェックや入力操作から通信しない。

#### 第7段階：リンク属性Linter

- `search/link_lint.py` にtarget/relの重複（構文エラー）、ページ内リンクの_blank（推奨の警告）、参照先id/旧式a要素nameの不存在（参照の警告）を追加。重複属性は複数行の場合も属性名の行を示す。
- 自サイト設定が有効な場合のみ、外部リンクのtarget未設定を任意設定で警告し、noopener不足を推奨の情報として示す。既存の同一タブ・名前付きtargetを未指定扱いしない。
- 設定画面のチェックボックスとローカル保存を接続。構文・推奨・参照の種類を日英で明示する。空の `#`、UTF-8パーセント表記、text fragment、コメント・エスケープ表示・raw textを区別する。
- 新規診断はHTML/WordPress HTMLの既存の手動・保存前チェックへ接続。MarkdownへのHTMLリンク診断は追加していない。WordPressの重大なブロック境界診断がある場合は新規リンク診断を抑制し、先に境界を修正できるようにする。
- 既存のWordPress・CSS・JSON・Linter・目次・アンカー生成・検索置換・変換の内部処理は変更していない。Linterは本文を書き換えない。

#### 第8段階：wp-conv共通化検討と独立EXEの接続

- `D:\PC\Python\wp_converter` のmain.py、high-securityフィルター、辞書、Linterを読み取り専用で確認。wp-convは `--gui` に対応している。git状態は作業前後ともクリーンで、ソース・設定・ビルドは変更していない。
- Regex-Padの分類器とwp-convのセキュリティフィルターは役割が異なる。wp-conv高セキュリティ側はHTTPを遮断する一方、Regex-PadはHTTPを内部/外部に分類する。この差を単純な置換で消さない。実際の共通分類器採用はwp-conv側の別作業とし、既存の変換・防御方針を維持した。
- `tests/data/link_classification_contract.json` に契約バージョン1・18例を追加し、Regex-Pad側の契約テストを実行。将来は同じ分類器バージョンをそれぞれのEXEへビルド時に同梱し、実行時の相互Pythonインポートや依存は作らない方針を `docs/LINK_COMPATIBILITY.md` に記録した。
- ユーザーの提案により「オプション → 設定 → 一般」にwp-conv実行ファイルの参照欄を追加。`wp_converter_executable` をローカルJSONに保存し、「オプション → wp-convを起動」で登録EXEを `--gui`・EXE側の作業フォルダー・引数リストで独立起動する。コマンドシェルは使用しない。
- EXE名は固定せず、絶対パスとRegex-Pad実行フォルダー基準の相対パスに対応。空欄で未連携、設定保存・Regex-Pad起動だけでは実行しない。参照先の存在・EXE拡張子・起動失敗を確認して通知する。
- 同じ場所・名前で更新すれば登録は維持できるが、将来も `--gui` が互換であることが前提。未保存本文の自動送信・出力先決定・自動変換や、将来の互換性の自動保証は含まない。実際の配布wp-conv EXEは起動せず、テストでは起動処理を模擬した。

#### 第9段階：回帰テスト

指定インタープリター `D:\Dev\venvs\venv_txt_edit312\Scripts\python.exe` を使用し、Qtテストは `QT_QPA_PLATFORM=offscreen` で実行した。

- **PASS**：`-m pytest tests -q` — **1,453件成功（31.37秒）**。今回追加は72件。目次・アンカー・検索置換・Linter・GUI・変換の既存回帰を含む。
- **PASS**：リンク検査・リンク診断・wp-conv接続・従来リンク機能・分類・設定の6テストファイル — **230件成功（1.81秒）**。
- **PASS**：模擬応答で、初期URL重複抑制、HEAD→GET、GETヘッダー後の中止、転送制限・ループ・不正転送・符号化URL、中止・再開、TLS/DNS相当エラー、Cookie/認証を再利用しない設定を確認。
- **PASS**：このPC内のHTTPサーバーと実際のQt Network APIで、HEAD、転送、GETフォールバック、404、実タイマーの期限切れとイベントループ継続を確認。外部の記事URLへはアクセスしていない。
- **PASS**：新Linterのbroken/fixed/valid control、複数行の属性位置、境界診断優先、本文不変、文法チェックから通信しないこと、設定UI・保存、JA/ENメッセージ整形、分類契約18例を確認。
- **PASS**：wp-convの参照先保存・再読み込み、参照ダイアログのキャンセル、絶対/相対パス、空欄・不存在・非EXE・ディレクトリーの拒否、空白を含むパスを独立した引数で渡すこと、起動失敗の通知を確認。実EXEの起動とは区別する。
- **PASS**：全体Ruff、全体Pyright（0 errors / 0 warnings）、変更JSON3ファイルの構文、`git diff --check`。main.pyの改行正規化についてGitの注意表示はあるが、空白エラーはない。
- 初回の新規テストではPySide6のrawHeader引数型により補助テスト2件が失敗したため、現環境のAPIに合わせて修正した。符号化URL取得の型指摘も解消し、上記の最終結果で全件成功を確認した。
- **PASS（限定）**：確認プロセスのみMeiryoを読み込み、リンク検査列・操作ボタンとwp-conv参照先欄をオフスクリーン表示して確認。確認画像はバックアップ用一時フォルダーに保存した。アプリのフォント設定は変更していない。
- **PASS**：実利用の `config.json` は作業前のSHA-256と一致。開発記録は最終追記前まで作業前と一致し、今回の計画項目の更新・記録のみを加えた。既存のLinter変更報告と過去リリース記録も保持する。

#### 第10段階：文書更新

- 日英READMEに1.9.0の開発対象とリンク機能・独立EXE接続への案内を追加。アプリ本体や配布物の版番号は変更していない。
- `docs_jp/LINKS.md` / `docs/LINKS.md` に設定、作成、編集、一括付与、手動通信、検査結果の意味、Linterの診断種別、wp-convの登録・起動、制約と検証範囲を記載。
- `docs/LINK_COMPATIBILITY.md` に現状比較・独立EXEの接続契約・将来の分類器共有方針を記録。
- `release_notes_draft.md` に公開前の1.9.0原稿を追記。`LINTER_MODIFICATION_REPORT.md` に今回の別モジュール追加と検証結果を追記。旧版の記録を削除・置換していない。

#### 変更ファイル一覧

- 新規：`links/check_targets.py`、`dialogs/link_checker.py`、`search/link_lint.py`、`integrations/__init__.py`、`integrations/wp_converter.py`。
- 新規テスト：`tests/test_link_checker.py`、`tests/test_link_lint.py`、`tests/test_wp_converter_integration.py`、`tests/data/link_classification_contract.json`。
- 更新ソース：`links/html_links.py`、`dialogs/link_dialogs.py`、`dialogs/link_controller.py`、`dialogs/options_dialog.py`、`settings/settings_manager.py`、`main.py`。
- 更新リソース：`resources/app_text_ja.json`、`resources/app_text_en.json`。
- 新規文書：`docs_jp/LINKS.md`、`docs/LINKS.md`、`docs/LINK_COMPATIBILITY.md`。
- 更新文書：`README_jp.md`、`README.md`、`release_notes_draft.md`、`LINTER_MODIFICATION_REPORT.md`、本ファイル。

#### 残る受け入れ・第11段階

- **UNVERIFIED**：Windows実画面での操作、IME、非標準DPI、実際の長文記事での性能・メモリー推移、外部HTTP(S)サイトの応答、WordPress実サイトでの保存・表示、配布Regex-Pad EXE、実wp-conv EXEの起動と更新後の互換性。
- wp-conv内への分類器導入は検討結果を基にした別作業。現状は独立EXEの参照先登録・起動までを実装した。
- 第11段階の正式リリースは未実施。ユーザーが実機・EXE・実サイトの受け入れ、ビルド、版番号・配布物の整合、コミット・公開を判断する。ソース段階の完了を公開完了とはしない。


### 14. regex-pad.spec / build.ps1の再点検（2026-12-08）

ユーザーから動作確認の報告と添付画像を受領し、ビルド設定の再確認・不足修正を依頼された。正本で変更したが、build.ps1やPyInstallerのビルド本体、既存EXEの更新・起動・公開は実行していない。第6〜第10段階の未コミット変更を保持した。

#### regex-pad.specの確認・修正

- 新規Pythonモジュールは静的importから収集可能であり、Pythonソースをデータファイルとして重複コピーする必要はない。リンク検査の必須モジュールであるPySide6.QtNetworkをhiddenimportsにも明示した。
- 現環境のPyInstallerのQtNetworkフックがQtネットワーク依存・追加ファイルを収集することを確認した。DLLを独自のパスから手動追加する変更はしていない。
- JSONの全体収集には旧table-update-backup-*フォルダーのJSONが入り得たため、旧バックアップ、tests、test_sample、sample、autosave、.depricatedを除外した。ルートの旧settings.jsonも内部データ同梱から除外する。analysis_casesと根拠・検証JSON、辞書、リソース、マクロ形式JSONの収集は維持した。
- config.json等の可搬設定は従来どおり内部バンドルのJSON収集から分け、build.ps1側の設定保持・コピーで扱う。配布物からすべての個人設定を除く公開用サニタイズの完了を意味しない。

#### build.ps1の確認・修正

- ビルド後のDLL読み込み検証にQt6Network.dll / QtNetwork.pydを追加。TLS通信バックエンドとしてSchannel/OpenSSLの少なくとも一方のDLLが存在して読み込めることを確認する。cert-onlyプラグインだけの場合は成功にしない。実際のHTTPS通信まで保証する検査ではない。
- JSONの検証条件をspecの除外条件に合わせた。specが意図的に除外したJSONを、後処理が同梱必須として扱う不整合を防ぐ。
- release_notes_draft.mdを文書コピー対象に追加し、docs/LINKS.md、docs_jp/LINKS.md、docs/LINK_COMPATIBILITY.mdの欠落をコピー前に検出する。
- docs / docs_jpフォルダーは既存処理ですでに全体コピーされる。リンク・連携の新モジュールを別EXEとして同梱する必要はなく、独立したwp-conv EXEもRegex-Padへコピーしない。
- 既存distの設定を優先する方針、config.jsonの保存、リカバリーデータの保全、実行中配布フォルダーへのビルド停止、CodexホストDLLの混入防止は維持した。既存distとソース側の設定を自動マージする変更はしていない。
- Set-PortableProjectPathsによる既存のフォルダー調整後も、新しいリンクドメイン・サブドメイン・推奨警告・wp-conv参照先が保持されることを実行テストした。

#### 文書・テスト

- readme.txt / readme_jp.txtの旧1.8.0表記を開発対象1.9.0に合わせ、リンク機能・独立EXE連携・新ガイドへの案内を追記した。アプリ本体の版番号、.specのEXE名、配布EXEそのものは変更していない。
- tests/test_build_packaging.pyを新規追加（11件）。PowerShellのASTから対象の補助関数だけを取り出し、一時フォルダー内で実行する。ビルドスクリプト全体をdot-sourceせず、PyInstallerやdist操作の本体は実行しない。
- JSONの収集と検証の一致、欠落・改変時の失敗、文書セットの事前検証とコピー、設定項目の保持、QtNetworkとTLS DLL検証を確認した。DLLの読み込みは模擬で、生成済みバンドルを実検査したものではない。

#### 正本での検証結果

指定Python D:\Dev\venvs\venv_txt_edit312\Scripts\python.exeを使用。全体のQtテストはQT_QPA_PLATFORM=offscreenで実行した。

- **PASS**：ビルド関連テスト2ファイル（test_build_packaging.py / test_pyinstaller_spec.py）22件成功（6.06秒）。
- **PASS**：現行tests全体1,464件成功（32.90秒）。旧バックアップ内のテストは対象外。
- **PASS**：全体Ruff、regex-pad.specを明示したRuff、全体Pyright（0 errors / 0 warnings）、specのコンパイル、PowerShell ASTの構文解析、git diff --check。改行正規化のGit注意表示と空白エラーは区別する。
- **PASS**：実プロジェクトを入力として文書コピー関数だけを一時フォルダーへ実行。必要なライセンス・文書が存在することを確認し、リリースノート・日英リンクガイド・共通化記録・日英テキストREADMEの6ファイルで元とコピーのSHA-256一致を確認した。
- **PASS**：作業前のバックアップとSHA-256一覧は C:\Users\cam_f\AppData\Local\Temp\regexpad_build_review_c1cbqrb8 に保全。実利用のconfig.jsonは今回の処理では変更しない。ビルド対象distへは書き込んでいない。
- **UNVERIFIED**：実ビルド、生成した配布物のDLL検証、EXE起動・HTTPS通信・wp-conv実EXE連携。今回の補助関数テストやユーザーからの動作報告とは区別する。

今回の変更ファイル：regex-pad.spec、build.ps1、tests/test_build_packaging.py、readme.txt、readme_jp.txt、SCRIPT_STEPS.md。既存の未コミット実装、ユーザー設定、既存dist、wp-conv側は変更・上書きしていない。


### 15. リンク画面の初心者向け入力・解説（2026-12-08）

ユーザーの依頼により、リンク管理のtargetを説明付き・入力可能なドロップダウン、画像のrel欄を複数選択チェックボックスに変更した。関連するリンク画面の説明・ホバーヘルプも追加した。ユーザーの追加指定どおり、バージョンは1.9.0のままとし、既存の版番号・バージョン表記を変更していない。正本に直接反映し、コミット・ビルド・公開はしていない。

#### 入力方法

- targetは未指定、_self、_blank、_parent、_topを意味の説明付きで選択できる。任意のウインドウ／フレーム名も直接入力できる。選択肢の説明文はHTMLの属性値に入れず、欄の下にも現在の意味を表示する。既存の大文字表記や独自名はそのまま読み込む。
- relはnoopener、noreferrer、nofollow、ugc、sponsored、externalを独立して複数選択できる。短い意味をラベルに表示し、各項目のツールチップで詳細を説明する。何も選ばない状態も許可する。
- 元文書の独自rel値は追加のチェック項目として表示し、解除しない限り保持する。未操作、または選択を元へ戻した場合は元の文字列をそのまま返し、大文字小文字・順序・空白を保持する。チェック項目を変更した場合も保持する既存トークンの綴りと順序は維持し、新たな標準トークンだけを小文字で追加する。
- 既存relの有効なASCII空白（タブ等）が、別の属性だけを編集する際に拒否されないよう、リンク編集コアの制御文字検証を調整した。targetの制御文字やrel内のNUL等は引き続き拒否する。
- 一覧選択・チェック操作・確認プレビューでは本文・変更状態・Undo履歴を変えない。従来どおり「編集を確認」→「適用」で確定し、1回のUndoで戻す。行切替時は未適用プレビューを破棄し、その行の値を読み込む。リンクがなくなった場合も入力欄をクリアする。

#### 説明・画面構成

- リンク管理の上部に操作順を表示し、一覧・URL・target・rel・プレビュー・各操作ボタン・通信検査・中止・期限に日英の解説やホバーヘルプを追加した。
- ドメイン設定の入力欄・サブドメイン・任意警告、リンク作成のURL・文字列・プレビュー・適用、一括付与のプレビュー・適用・キャンセル、リンクメニューにも説明を追加した。今回の範囲はリンク関連画面で、アプリ全体の全ウインドウを改修したという意味ではない。
- rel項目が増えても扱えるよう、その欄にスクロール領域を設けた。初期高さは画面に合わせて調整する。日本語の表示とtarget候補一覧をオフスクリーンで描画して確認した。
- 日英リンクガイドを更新した。判定・ネットワーク検査・設定保存・変換処理・ビルド設定には機能変更を加えていない。新規依存もない。新しいPython入力部品は静的importで収集される。

#### 正本での検証

指定Python D:\Dev\venvs\venv_txt_edit312\Scripts\python.exeを使用。QtテストはQT_QPA_PLATFORM=offscreenで実行。

- **PASS**：新しい入力部品・説明のテスト22件。標準と任意のtarget、JA/EN、大文字保持、rel複数選択・独自値・元文字列保持、行切替・空一覧、プレビュー非変更、適用・Undo/Redo、有効な空白と不正制御文字を検証。
- **PASS**：リンク入力部品・既存リンク機能・通信検査の3ファイル107件成功（1.32秒）。
- **PASS**：現行tests全体1,486件成功（34.49秒）。
- **PASS**：全体Ruff、全体Pyright（0 errors / 0 warnings）、変更JSONの構文、git diff --check。
- **PASS**：作業前と比較し、config.jsonのSHA-256と既存リソースのすべてのキーの値が不変。前回までのSCRIPT_STEPS.mdを保持し、この記録を追記した。
- **PASS（限定）**：確認プロセスだけMeiryoを読み込み、1150×720の管理画面、target候補、ドメイン設定、一括付与の確認画面を描画して確認。表示確認から通信は開始していない。
- **UNVERIFIED**：Windows実画面での新入力部品の操作、IME・非標準DPI、配布EXE。バージョン1.9.0を維持し、EXE再ビルドはユーザー担当のまま。現在起動中の旧プロセスや既存EXEを直接書き換えてはいない。

変更ファイル：新規 dialogs/link_attribute_widgets.py、tests/test_link_attribute_widgets.py。更新 dialogs/link_dialogs.py、dialogs/link_controller.py、links/html_links.py、resources/app_text_ja.json、resources/app_text_en.json、docs_jp/LINKS.md、docs/LINKS.md、SCRIPT_STEPS.md。

変更前ファイル・SHA-256、確認画像は C:\Users\cam_f\AppData\Local\Temp\regexpad_link_help_359pfxta に保全した。


### 16. Ver.1.9.0のGitHub Release公開（2026-12-08）

ユーザーからビルド後の操作確認報告とGitHub Releaseへのアップロード依頼を受領し、Ver.1.9.0を公開した。

- 公開URL：https://github.com/Flopbrane/regex-pad/releases/tag/v1.9.0
- 正規の公開先はFlopbrane/regex-pad。ローカルoriginの旧regex-mini-pad URLからの移転先をAPIで確認した。既存の他バージョンの公開物・下書きは変更していない。
- 公開タグv1.9.0は、ビルドに対応するコミット96fb5875d5937cf61a746bbc9ff312a1f8322eefを指す。mainへ新規コミットやpushはせず、Release公開に必要なタグをGitHub側で作成した。
- アプリEXEのPythonコード128モジュールとmodule_cleanerのエントリー1件を、該当コミットからコンパイルしたコードと比較して一致を確認した（ビルド場所に依存するco_filenameのみ正規化）。公開用に残したアプリのリソース・JSON等33件も、改行形式を正規化してコミットと一致した。
- 元のZIPと動作確認済みフォルダーのEXEが一致した。公開用ZIPのEXE/DLL/PYD等70ファイルも、そのフォルダーとSHA-256一致。EXEは再ビルド・パッチしていない。
- 正本のdist/regex-pad_Ver.1.9.0と元のdist/regex-pad_Ver.1.9.0.zipを残し、公開専用のZIPをdist/github_releases/v1.9.0に作成した。個人設定、色の個人設定、ショートカット設定、個人プリセット、復元・ログ・開発用監査データ等137項目を除外。必要な辞書・翻訳・既定の配色・ライセンス・プレビュー実行環境は保持した。
- 公開コピーのSOURCE_CODE.md / BUILD_SOURCE_INFO.mdに対応コミット・バージョン・依存部品の確認情報を記載し、RELEASE_NOTES.mdを追加した。公開用READMEの先頭にリリース案内を加えた。元のソースファイルや元ZIP内の文書は変更していない。
- 対応ソースZIPはgit archiveで同コミットから作成し、ビルドに必要な未追跡のDELET_ITEMS_LIST.mdひな形、EditorSettings既定値のconfig.json、RELEASE_BUILD_INFO.mdを追加。ルートcolor_presets.jsonはコミット済みで、同梱既定配色と同じことを確認した。利用者のドメイン・wp-conv参照先等はソースZIPの初期設定に含めていない。
- アプリ本体のGPLと既存の第三者通知・LICENSESを保持した。アプリソースとの対応確認は、第三者部品全体の対応ソース義務を独立に完了したとの主張ではない。

公開添付：

| ファイル                    |  バイト数 | SHA-256                                                          |
| --------------------------- | --------: | ---------------------------------------------------------------- |
| regex-pad_Ver.1.9.0.zip     | 145178372 | 74627a844c00a0cfb5117743483fcbb27f0ae748ab41f7ad5a7cd646d8e59c16 |
| regex-pad-source-v1.9.0.zip |   2992293 | d617297a6a2c7cb6599a47fe4532a393e70d2913556f7a703a643e185c68abc2 |
| SHA256SUMS.txt              |       186 | 2d504522641fd76ed74ec8131f869b2f6b6df94fc9e054a54c70bcd560f01357 |

- **PASS**：公開用ZIPとソースZIPの整合性検査。ソースの初期設定・必須ビルド入力を確認。
- **PASS**：動作確認済み配布フォルダーに対し、ビルドスクリプトのDLL検証関数だけを実行し、QtCore/Gui/Widgets/Network、qwindows、TLSバックエンドの読み込みを確認した。ビルド本体は実行していない。
- **PASS**：GitHub側の3添付のサイズ・SHA-256がローカルと一致。公開後にタグのコミット、draft=false、prerelease=false、Latest=v1.9.0を再確認した。
- **PASS**：既存の元ZIPのSHA-256が公開準備前と一致。元のユーザー配布物を変更していない。
- 今回はアプリコードを変更していないため、前回の1,486件成功というソース検証記録を参照し、同じテストの再実行はしていない。操作確認はユーザー報告に基づく。全サイト・IME/DPI・長文性能・WordPress実サイトの網羅的な受け入れを新たに確認したという意味ではない。
- 公開用ファイル、タイトル・説明、ローカル照合記録、GitHub応答はdist/github_releases/v1.9.0に保管した。この公開記録の追記は未コミットのまま残し、公開タグのソースコミットを後から移動させない。


### 17. 実践リファレンス初版（2026-12-09 JST）

ユーザーの実装依頼に基づき、ヘルプに「実践リファレンス（日本語）」を追加した。
正規プロジェクト D:\PC\Python\regex_pad_project で直接編集・検証した。worktreeからの転送は行っていない。

- HTML・CSS 5項目、WordPress 10項目、デザイン支援5項目、トラブルシューティング5項目の計25教材と一覧ページを追加。
- 各教材は概要・基本構文・属性／設定・階層・コピー用サンプル・実際の描画・操作例・注意・事例・参考資料の10節構成。
- 文字サイズ、文字／背景／枠の配色、余白、表の幅／レイアウトをJavaScriptで操作できる。コピー不可時は選択済みテキストを表示して手動コピーを案内する。
- 教材は resources/help/ に独立配置。既存のresources同梱処理で配布対象になるため、spec/build.ps1の変更は不要。新しいメニュー機能を既存EXEへ反映する初回には本体の再ビルドが必要。
- Python実行ではプロジェクト直下、EXE実行ではEXE横のhelp/を優先し、なければ同梱教材を参照する。外部教材は一式配置。JSONはサブメニューを開くたびに再読み込みし、教材追加に本体変更を要しない。
- JSON不正、欠損HTML、フォルダー外参照、HTML以外の参照、ブラウザー起動失敗を扱う。既存の使い方・スキーマ参照を保持し、編集内容・カーソル・dirty stateへ干渉しない。
- ユーザー提示の &lt;br\s*/?&gt; → <br> という疑似マクロ例をHTMLエスケープ教材へ収録。表の範囲を選択して任意実行する注意を付けた。原稿や疑似マクロ設定の自動変更は行っていない。
- WordPressのコメント／JSON／保存HTMLの照合とブラウザー描画を区別。core/detailsとcore/accordionも区別した。各教材に公式参考リンクを付けた。
- Linterページは現行app_text_ja.jsonの *_lint.* キーを静的採録。将来の診断追加時には更新が必要。教材一覧index.htmlも静的HTMLで、追加時はmenu.jsonと両方更新する。

変更ファイル:

- main.py（メニューへの接続のみ）
- reference_help.py（新規、JSON検証・パス解決・ブラウザー起動）
- resources/help/ 配下30ファイル（25教材、index.html、menu.json、共通CSS/JS、README.md）
- tests/test_reference_help.py、tests/reference_help_tools.test.mjs（新規）
- README.md、README_jp.md、SCRIPT_STEPS.md

検証（指定Python: D:\Dev\venvs\venv_txt_edit312\Scripts\python.exe）:

- **PASS**: 新規Pythonテスト13件。教材とローカル依存ファイル、メニュー更新、個々の項目の起動先、不正JSON・不正パス・欠損ファイル・起動失敗、外部配置の優先、編集内容・カーソル・dirty stateの保持を検証。
- **PASS**: node --test tests/reference_help_tools.test.mjs、5件。CSS生成、入力変更、リセット、単位・親サイズ、コピー成功／拒否時の案内を検証。これはブラウザー描画ではなくJavaScriptロジックの単体テスト。
- **PASS**: python -m ruff check .、python -m pyright（0 errors / 0 warnings）、git diff --check。
- **FAIL（全探索）**: python -m pytest -q は1574 passed / 7 failed / 4 skipped。5件はtable-update-backup-20261207-072105-796/tests内の古い期待値（メニュー項目・枠余白）で失敗。残り2件はtests/test_build_packaging.pyのmissing/corrupted異常系で、PowerShellの標準エラーをUTF-8として読む際のUnicodeDecodeErrorによりstderrがNoneになり失敗。これらのソースと期待値は本作業では変更していない。
- **PASS（対象を明示）**: python -m pytest tests -q で上記配布検証2件を--deselectすると1493 passed / 4 skipped / 2 deselected。現行tests/を対象にした検証であり、全探索が全件成功したという意味ではない。
- **UNVERIFIED**: ブラウザー実画面での教材描画・操作・クリップボード。file://教材へのブラウザー操作はURLポリシーにより拒否された。迂回は行っていない。
- **UNVERIFIED**: 新機能を含む配布EXE、実機でのメニューからのブラウザー連携、実WordPressへの全教材の受け入れ。EXEビルド・パッケージ・公開・Gitの変更操作は行っていない。

既存の未コミット変更 docs/LINK_COMPATIBILITY.md は編集せず保持した。


### 18. 配布設定の初期化と設定画面のデフォルト復元（2026-12-09 JST）

ユーザー依頼の2点を正規プロジェクト D:\PC\Python\regex_pad_project に直接実装した。

- build.ps1のconfig.jsonコピー・旧配布版からの引き継ぎを外し、settings.release_defaultsでEditorSettings()の初期値から配布先config.jsonを生成する。開発用config.json/settings.jsonは変更しない。config.jsonが開発ルートに存在しなくても生成できる。
- 生成は一時ファイルへの書き込み・flush/fsync・内容検証後に置き換える。ビルド最後にも全キー・全値を初期設定と比較し、個人パス・ドメイン・追加キー・値型の違いなどが残ればビルドを失敗させる。
- 現行の設定ファイル名はconfig.json。旧settings.jsonは既存specの除外対象のまま。regex-pad.specの変更は不要。
- 配色プリセット、ショートカット、ユーザー辞書、疑似マクロなど別管理のデータの扱いは変更していない。先に指摘したヘルプ全拡張子の検査や外部help/の退避は、今回の依頼範囲に含めず実装していない。
- 設定画面の左下に「デフォルトに戻す」（英語表示Restore defaults）を配置。この設定画面の全項目を共通のEditorSettings()初期値に戻す。OKまでアプリへ適用・保存せず、キャンセルで破棄する。別画面で管理するリンク設定等はこのボタンの対象外。
- ボタンがEnterの既定動作にならないようautoDefaultを無効にした。非表示で保持しているバックアップ保持件数・日数もset_valuesで正しく初期化する。

変更ファイル（今回分）: build.ps1、settings/release_defaults.py（新規）、dialogs/options_dialog.py、resources/app_text_ja.json、resources/app_text_en.json、tests/test_release_defaults.py（新規）、tests/test_options_dialog.py、tests/test_pyinstaller_spec.py、README.md、README_jp.md、SCRIPT_STEPS.md。

検証（指定Python D:\Dev\venvs\venv_txt_edit312\Scripts\python.exe）:

- **PASS**: 関連テスト29件。配布先の既存個人設定の初期化、開発設定保持、非初期値検出、置き換え失敗時の原本保持・一時ファイル除去、CLI生成と検証、設定画面の全表示値・保持値の復元、左下配置、OK/キャンセルによる反映可否、編集中本文・dirty state保持を確認。
- **PASS**: 現行tests/の全体検証は1504 passed / 4 skipped / 2 deselected。除外した2件は前項で確認したtests/test_build_packaging.pyのPowerShell標準エラー文字コード問題（missing/corrupted）。今回そのテストや関連処理は修正していない。
- **PASS**: Ruff全体、Pyright全体（0 errors / 0 warnings）、git diff --check。
- **PASS**: PowerShell ASTによるbuild.ps1構文検査。ASTから今回追加した生成・検証コマンド2つだけを抽出し、一時フォルダーを配布先として実行した。開発ルートconfig.jsonの実行前後SHA-256一致も確認。build.ps1本体やPyInstallerは実行していない。
- **UNVERIFIED**: 新機能入りEXEビルド・配布EXE動作・Windows実画面でのクリックや非標準DPI。GUIはoffscreenで検証した。Gitのcommit/pushや公開も行っていない。

先行のヘルプ実装と、既存のdocs/LINK_COMPATIBILITY.mdのローカル変更は保持した。


### 19. Ver.1.9.1公開準備・GitHub下書き保存（2026-12-09 JST）

ユーザーのリリース依頼に基づいて準備した。直前の会話には1.8.1という表記があったが、最新ZIP名regex-pad_Ver.1.9.1.zipと既存の公開済み1.9.0から、対象を1.9.1と判断した。

- 対応コミットe216f8f11d75ecfdd78dd7d52ae01960d511bf50がGitHubに存在することを確認。
- ユーザービルドのEXE内のアプリコード129モジュールとmodule_cleanerエントリー1件を対応ソースと照合した（co_filenameのみ正規化）。ヘルプ等62リソースも対応ソースと一致。
- 公開用コピーをdist/github_releases/v1.9.1へ作成。元ZIP・元フォルダーは保持した。個人用プリセット・ショートカット・ログ・開発監査記録等109ファイルを除外し、初期config.json・標準配色・対応ソース情報・リリースノートを配置。
- EXE/DLL/PYD70件が元ZIP・元フォルダー・公開ZIP間ですべてSHA-256一致。ヘルプ30ファイル（26HTMLを含む）の収録とZIPのCRCを確認。
- 対応するgit archiveベースのソースZIPと初期ビルド入力、SHA256SUMS.txtを用意。新しいcommit/push・EXEビルドは行っていない。
- 公開ZIP SHA-256: 8142f1efb3f8d3bb93448dd7f1e347b184359f32972cf9cb59dc39543fbec0b1
- ソースZIP SHA-256: 61d930605f15c2eb5c341dfa77f361eef8277f49c4416de4e86ba6f154c4fbf1
- GitHub下書き: https://github.com/Flopbrane/regex-pad/releases/edit/untagged-cc22366ade4bb9af38ee
- タイトル「Regex-Pad Ver.1.9.1 — 実践リファレンスと設定の初期化」、タグv1.9.1、対象e216f8fを入力し、保存成功を確認。
- **BLOCKED**: Chrome拡張の「ファイルのURLへのアクセス」が無効で、file chooserのsetFilesによる添付が失敗。許可の変更は行っていない。下書きは保存済みだが、添付3点は未完了、Publishは実行していない。ユーザーが許可を有効にした後、保存済み下書きから添付・公開を続ける。


### 20. Ver.1.9.1公開完了（2026-12-09 07:32 JST）

ユーザーがChrome拡張のファイルURLアクセスを有効にした後、保存済み下書きから再開した。

- 公開URL: https://github.com/Flopbrane/regex-pad/releases/tag/v1.9.1
- GitHub Release ID: 474414548。タグv1.9.1、対応コミットe216f8f11d75ecfdd78dd7d52ae01960d511bf50。
- 公開用ZIP、対応ソースZIP、SHA256SUMS.txtの3点を添付。GitHub側のdigestとローカルSHA-256が3点すべて一致することを公開前に確認した。
- Publish releaseを実行し、公開ページ・Latest表示を確認。公開後APIでもdraft=false/prerelease=false、対象コミットと添付を確認。
- 元のZIP・EXE・ソースコミットは保持。再ビルド、新規commit/pushは行っていない。
- 公開用ファイルと検証資料はdist/github_releases/v1.9.1に保存。前項19のアップロード阻害は解消済み。


### 21. 内容幅のカスタム表とルーラー・折り返し修正（2026-12-09 JST）

ユーザーのMAKE_TABLE_REPLACE.md / REGEX_PAD_RENOVATION.mdを正規プロジェクトで読み、最新の会話指定を優先して直接改修した。両指示書と、先行のSCRIPT_STEPS.mdの変更は保持した。

表の変更:

- Markdown表・既存wp:tableからwp:htmlへ変換する経路に、表の構造タグだけを処理するeditor/custom_table.pyを追加。
- 最新指定「描画領域に関係なく文字列の長さ基準」を優先し、figure/tableはwidth:max-content、table-layout:auto、セルはnowrap。外側divだけmax-width:100%/overflow-x:autoとして、画面幅で引き伸ばさず、超過分を横スクロールする。
- 文字はfont-weight:bold。thは既定でtext-align:center、tdは既定でleft、両方vertical-align:middle、padding:5px 10px。既存の明示的な左右揃え・配色・リンク・セル結合・実br・エンティティ・コードなどは保持。新しいstrongタグを自動追加しない。
- has-fixed-layoutを除去し、既存width/padding等と新しい制御プロパティの競合を解消する。無関係のスタイルは保持する。
- 指示書のauto幅・自動折り返し・top/10pxとは異なるが、会話での内容幅・middle/5px指定に合わせた。CSV/TSV/SSVのデータ解析は変更しない。
- wp-conv単体のプロジェクト・EXEは変更しない。指示書のbrエスケープ追加提案も今回のCSS修正には含めていない。既存記事を自動書き換えしない。

ルーラーの原因と変更:

- QPlainTextEditで、設定値×文字幅をviewport幅として確保していたため、QTextDocumentの左右余白（各4px、計8px）が有効本文幅から差し引かれていた。整数メトリクスと、ガイド／ルーラーの別々の原点計算も整理した。
- 文書フォントとviewport描画デバイスでQFontMetricsFの0幅を測定し、API境界まで小数を保持。viewport幅は設定本文幅＋文書左右余白として確保する。スクロールバー・viewportのサイズ変化時にも再計算する。
- 本文原点をcontentOffset＋documentMarginで共通化。ルーラーはviewportの実座標をマッピングし、目盛り・クリック位置・本文ガイドを一致させる。
- 数字は本文から独立した9pt。専用フォントのメトリクスで高さ・ベースライン・目盛り高さを決める。本文FontChange/ApplicationFontChange/DevicePixelRatioChangeと既存のイベントで更新し、タイマーは追加しない。
- 設定は従来の半角0相当の表示幅を維持。比例幅フォントを強制変更せず、全角／ピクセル／実文字数などの追加モードや新規設定キーは追加しない。

変更ファイル:

editor/custom_table.py（新規）、editor/wordpress_markdown_converter.py、editor/text_editor.py、editor/ruler.py、tests/test_custom_table_layout.py（新規）、tests/test_ruler_layout.py（新規）、tests/test_wordpress_markdown_converter.py、tests/test_delimited_table_dialog.py、docs_jp/TABLE_RULER.md（新規）、README.md、README_jp.md、SCRIPT_STEPS.md。

検証（指定Python D:\Dev\venvs\venv_txt_edit312\Scripts\python.exe）:

- **PASS**: 現行tests/は1568 passed / 4 skipped / 2 deselected。検索置換、Undo、選択範囲の表変換、Linter、設定・配布初期値などの既存回帰も含む。
- **FAIL（既存）**: 除外したtest_build_packaging.pyのmissing/corrupted 2件を別途実行し、従来と同じPowerShell stderrのUnicodeDecodeErrorからのTypeErrorを再確認。今回の改修とは別件であり、未修正。
- **PASS**: Ruff全体、Pyright全体（0 errors / 0 warnings）、git diff --check。
- **PASS**: WindowsのArial/Consolas/Yu Gothic UIフォントを明示ロードしたoffscreenルーラーテスト63件。サイズ10/13/16/20pt×列8/10/20/40/80、基準0の実際のQTextLineによる折り返し・幅・ガイド差1.1px未満、ラベル9pt保持、行番号桁数変化・非表示・横スクロール・Undo/Redo、比例幅Wとiの差を確認。
- **PASS**: QT_SCALE_FACTOR=1.25および1.5の別プロセスで、上記63件がそれぞれ成功。これはQtの模擬倍率検証であり、Windowsの物理画面設定変更ではない。
- **PASS**: ソースHEADの旧クラスと改修後を実フォントArialで比較。設定8・13ptでは基準0=9px、viewport72→80px、有効幅64→72px、1行7→8文字。20ptでは0=15px、viewport120→128px、有効幅112→120px、7→8文字。
- **PASS（offscreen描画）**: Yu Gothic UI本文13pt/20ptの描画画像を確認し、数字ラベルのサイズと高さが変わらず欠けていないこと、折り返しとガイドの位置を確認。最初のoffscreen描画ではOSフォント未発見により豆腐表示となったため、上記の実フォント明示ロード後に再検証した。アプリにOSフォントの強制ロード処理は追加していない。
- **UNVERIFIED**: 実WordPressテーマ上の横スクロール・CSS競合、Windows実画面のクリック・IME・マルチモニター移動、配布EXE。バージョン番号変更・EXEビルド・Git操作・公開は行っていない。


### 22. 行番号ドラッグによる複数行選択（2026-12-09 JST）

ユーザー依頼により正規プロジェクト D:\PC\Python\regex_pad_project に直接実装した。

- 原因: LineNumberAreaにはmousePressEventだけがあり、移動・リリース時の処理と選択起点の保持がなかった。
- 行番号を左ボタンで押した行をQTextCursorで保持し、上下のドラッグ先まで論理行全体を選択する。上下反転・範囲縮小に対応。
- 単クリックは従来どおり行末改行を含めない。折り返し行も本文全体を選ぶ。複数行ドラッグは最後の行の改行も含め、最終行には存在しない改行を追加しない。UTF-16位置はQtのblock/cursorで扱う。
- 左ボタン解放・本文変更・左ボタンなしの移動で古いドラッグ起点を解除。右ボタンで選択範囲を拡張しない。本文変更やUndo操作は選択自体では発生しない。
- 行番号欄の上下端を越えた移動イベントでスクロールして選択を延ばす。静止したポインターでスクロールし続けるタイマーは追加していない。

今回の変更ファイル: editor/line_number_area.py、editor/text_editor.py、tests/test_line_number_drag.py（新規）、docs_jp/HOW_TO_USE_jp.md、SCRIPT_STEPS.md。先行の表・ルーラー改修とユーザー指示書は保持した。

検証（指定Python D:\Dev\venvs\venv_txt_edit312\Scripts\python.exe）:

- **PASS**: 関連テスト22件。新規の行番号ドラッグテスト7件で、上下ドラッグ、範囲反転・縮小、ボタン解放後の固定、折り返し・空行・最終行・絵文字、端でのスクロール、コピー／削除／Undo／Redo、本文変更後の起点解除を確認。既存の単クリック・行番号非表示時の行頭クリック・矩形選択も回帰確認。
- **PASS**: 現行tests/の全体検証1575 passed / 4 skipped / 2 deselected。除外は前項までで失敗を確認した既存のPowerShell stderr文字コード問題2件。今回は同2件のコードを変更していない。
- **PASS**: Ruff全体、Pyright全体（0 errors / 0 warnings）、git diff --check。
- **UNVERIFIED**: Windows実画面での実マウスの捕捉／ウィンドウ外ドラッグ、IME／非標準DPIでのこの操作、配布EXE。テストはoffscreenのQtマウスイベントで検証。EXEビルド・バージョン番号変更・Git commit/push・公開は行っていない。


### 23. Ver.1.9.2 GitHub Release公開（2026-12-10 06:32 JST）

ユーザーよりScript版動作テスト・build・build後EXEテストの完了報告とリリース依頼を受領し、公開した。

- 公開URL: https://github.com/Flopbrane/regex-pad/releases/tag/v1.9.2
- GitHub Release ID 475848815。タグv1.9.2、対象be641fe3d636b467b4cd38762ba93ef065e5ff2a。公開画面のLatest表示と、公開後APIでdraft=false/prerelease=falseを確認。
- ビルド済みEXE内のアプリコード130モジュールとmodule_cleanerエントリー1件を、対応コミットのソースと比較し一致を確認（co_filenameのみ正規化）。62リソースもソースと一致。
- ユーザーの元ZIP・元フォルダーを保持。公開用コピーから個人用プリセット・ショートカット・ログ・開発監査等109ファイルを除外し、初期config.json・標準配色・公開情報を同梱した。EXE/DLL/PYD70ファイルのSHA-256は元ZIP・元フォルダー・公開ZIP間で一致。
- 公開用ZIP、対応コミットのgit archiveを基にしたソースZIP、SHA256SUMS.txtを添付。3点ともGitHub側digestとローカルSHA-256が一致。ZIPのCRCも確認。
- 公開ZIP: 145252774 bytes / f2d870245f865d431d82e648e11656bddcb38ed3c11b69d1bab4adc113c34a18
- ソースZIP: 3070513 bytes / b726eeaa343cc2d56ee434a6fad20ff7117059c45c22fca5633fe56c1a4034cd
- SHA256SUMS.txt: 186 bytes / 82f76e36a24c1e6b55d7ea8cb9d28b51a158db92ca083effbcaa925f970ca4c0
- リリース本文に表・ルーラー・行番号ドラッグ選択の改善、既存設定との互換性、ユーザーの実機テスト完了報告、前回記録した1575成功・4スキップ・既存問題2件除外の確認範囲を記載。
- 公開用ファイル・監査資料・公開控えはdist/github_releases/v1.9.2へ保存。今回アプリソース変更・commit/push・EXEの再ビルドはしていない。ソースが変わっていないため自動テストの再実行もしていない。


### JSONモード・一般JSON階層エディター（2026-12-11 JST）

- ユーザーの `ADD_JSON_EDITOR_Vre.2.md` に沿った実装依頼を受け、正本 `D:\PC\Python\regex_pad_project` に直接反映。設計書の「実装しない」は今回の明示的な実装依頼で更新された対象範囲として扱った。
- 変更ファイル：`editor/edit_mode.py`、`editor/json_structure.py`（新規）、`dialogs/json_outline_panel.py`（新規）、`dialogs/heading_outline_dock.py`、`main.py`、`resources/app_text_ja.json`、`resources/app_text_en.json`、`tests/test_json_editor.py`（新規）、`docs_jp/JSON_EDITOR.md`（新規）、本記録。
- JSONモードと .json の自動判定、左側の見出しパネルとの切り替え、折りたたみツリー、階層パス、本文との移動、JSON用右クリック操作、値の型を保持した範囲編集、明示的な整形を追加。WordPress用の見出し・目次操作は維持。
- 括弧・カンマ・引用符などの不整合を厳密なJSON構文として検出。行・列、説明、エラー位置への移動を表示。不正JSONや重複キーで誤ってツリー編集・整形しない。本文変更・タブ切り替え時は未適用の値を破棄し再選択する。
- 原文位置を保持し、値の適用は対象範囲だけをUndo可能な1操作で置換。HTML/CSS文字列のJSONエスケープとHTML実体参照は区別。閲覧だけでは本文・変更状態を変えない。数値表記は整形でも保持。UTF-16と日本語・絵文字を確認。
- カーソル移動では全文再解析しない。定期タイマーなし。約10万文字超の本文変更ではツリーを無効化し、明示的な検証で再構築。原文100万文字・深さ100段・2万項目を超える場合は理由を表示して本文編集を維持。
- PASS：指定Python 3.12で関連44件、全体 `pytest tests -q --disable-warnings -k "not test_powershell_json_verification_agrees_with_spec_selection or none"` は1600 passed / 4 skipped / 2 deselected。追加したJSONテスト25件を含む。
- FAIL（既存）：除外なしの `pytest tests` は1598 passed / 4 skipped / 2 failed（その後、追加テスト2件と大文書制御を確認して上記最終回帰を実行）。失敗は test_build_packaging.py の missing/corrupted で stderr=None を検索する既知のTypeError。今回そのテスト・ビルド処理は変更しない。
- 補足：最初のルート全体 `pytest` はバックアップフォルダー内の旧テストも収集し、現行UIとの不一致4件で停止（76 passed）。以後は正規の tests/ を対象に検証。
- PASS：Ruff全体、Pyright全体（0 errors / 0 warnings）、git diff --check。Qt offscreenでメイン画面の描画結果を目視確認。物理画面での操作確認ではない。
- 性能参考（同一ホスト・指定venv・Qt offscreen、ツリー全再構築10回）：43,092文字/1,201項目で中央値21.42ms、最大22.49ms。433,892文字/12,001項目で中央値688.48ms、最大1015.70ms。これを根拠に大文書の自動更新を制限した。最大値は10標本のnearest-rank p95にも相当。純Python解析部分のtracemallocピークはそれぞれ0.42MiB/4.19MiBであり、Qt側を含むプロセスメモリーではない。実入力の遅延や性能向上を示す測定ではない。
- UNVERIFIED：Windows実画面でのマウス・IME・DPI操作、配布EXE。ビルド、版番号変更、commit/push、リリースは実施していない。既存のローカル変更と両設計書は保持。


### JSON構文配色・オプションの言語別配色タブ（2026-12-11 JST）

- ユーザーのキー・値・対応括弧の色分け、およびオプションで言語ごとに配色を選ぶ依頼を実装。
- 新規ファイル：`editor/json_syntax.py`、`editor/syntax_colors.py`、`dialogs/syntax_colors_widget.py`、`tests/test_syntax_colors.py`。
- 更新ファイル：`editor/text_editor.py`、`dialogs/json_outline_panel.py`、`dialogs/options_dialog.py`、`settings/settings_manager.py`、`main.py`、`resources/app_text_ja.json`、`resources/app_text_en.json`、`tests/test_options_dialog.py`、`docs_jp/JSON_EDITOR.md`、本記録。
- JSONのキー・文字列・数値・真偽値/null・区切り記号を色分け。対応する {} / [] は階層ごとの6色で表示。エスケープされた引用符と文字列内の括弧を除外。分割されたキーとコロン、複数行の入れ子、閉じ括弧の型不一致を確認。正確な構文検査は既存JSONパネルを使用。
- Qtのブロック単位で状態を伝播し、直前のコンテナー状態が変わった場合に後続を更新する。状態は現存ブロックのuserdataに保持し、過去の状態キャッシュを蓄積しない。新規タイマー・全文定期スキャン・依存パッケージなし。
- 「言語別配色」タブは現在JSONとJavaScriptに対応。標準・鮮明・色分けなしを言語別に選択し、背景に合わせて明暗調整。config.jsonのsyntax_color_profilesに保存、再起動・新規タブへ反映。キャンセルとデフォルト復元対応。既存HTML等の色指定は従来の配色タブを維持。
- 将来の言語IDは設定読込で安全な文字種を検証して保持し、対応言語登録とトークン解析追加でUIを拡張できる構成。未知言語への構文解析を自動生成する機能は未実装。
- Qtの表示書式・フォント変更でもtextChangedが通知されるため、JSONパネルでは原文が同じなら再解析・ツリー再構築を避け、revisionを同期。これにより配色変更時の選択と未適用の入力を保持。
- PASS：新規配色テスト10件、JSON編集を含む関連35件。全体 `pytest tests -q --disable-warnings -k "not test_powershell_json_verification_agrees_with_spec_selection or none"` は1610 passed / 4 skipped / 2 deselected（39.91秒）。除外は以前から記録済みのPowerShell検査stderr=Noneの2件。今回はビルド処理を変更していない。
- PASS：Ruff全体、Pyright全体（0 errors / 0 warnings）、git diff --check。Qt offscreenでJSON本文・ツリーの配色、オプションのタブの描画結果を目視確認。日本語・絵文字のUTF-16範囲、編集後の括弧色伝播、Undo、暗い背景、色分け無効、設定の独立性・保存復元をテスト。
- UNVERIFIED：物理画面でのマウス/IME/DPI、配布EXE。版番号変更、ビルド、commit/push、公開は行っていない。
- 今後の検討：ユーザーから言語別の簡易LinterをJSONルールで追加する案が示された。言語固有の構文解析と、ユーザー定義の追加検査ルールを分ける方針を説明。今回、汎用のJSON定義Linterは実装していない。


### Ver.1.10.0 GitHub Release公開（2026-12-12 10:24 JST）

- 公開URL: https://github.com/Flopbrane/regex-pad/releases/tag/v1.10.0 。Release ID 479052374、タグv1.10.0、対象9aa70b9955806e774cf4d0dea168500a63f8e3ee。ブラウザーのLatest表示とAPIのdraft=false/prerelease=falseを確認。
- ユーザーからScript実行確認・再ビルド・ZIP作成の報告と公開依頼を受けて公開。今回ビルド後EXEの実画面テスト結果は未報告としてリリース本文で区別。
- 元ZIP・元フォルダーを保持。dist/github_releases/v1.10.0の公開用コピーに初期config.json・標準色を同梱し、個人プリセット・ショートカット・ログ・開発記録109ファイルを除外。macro/ と macro/preset_json_files/ の空ディレクトリーを明示同梱し、以前の公開準備で空フォルダーが消えた件に対応。
- EXE内135アプリモジュールとmodule_cleanerの1モジュールを対象コミットのコードと比較し一致（co_filenameだけ正規化）。62リソースを比較。EXE/DLL/PYD70ファイルは元ZIP・元フォルダー・公開ZIPでSHA-256一致。ZIP CRC、初期設定、マクロ保存先も確認。
- 本体ZIP 145278166 bytes / SHA-256 d2d32e1d5706a3af9de67c8ec7b0d13d192912c7f57dded02e5ef9af7babf55b。
- ソースZIP 3090224 bytes / SHA-256 3c687d4506bc05f83ac7fea91eaa510a78cac90a3f05e7fa129f147343c06623。
- SHA256SUMS.txt 188 bytes / SHA-256 e7a95c1b6a0f553c15d04945f875c33877762c64e2933ff4510bdb4f228f8ec7。
- 3添付すべてGitHub側digestと最終ローカルSHA-256が一致してから公開。公開後にも3添付と公開状態をAPIで確認し、github-published.jsonに保存。
- 本文にJSON階層編集・構文配色・言語別配色、サイズ上限と未対応項目、開発時の1610成功/4スキップ/既知2件除外を記載。
- アプリソース・版番号・ビルド定義は変更せず、commit/push・EXE再ビルドは未実施。ソース変更がないため回帰テストは再実行していない。


### 設定メニューからのオートインデント・JSONL対応（2026-12-12 JST）

- ユーザーの字下げ幅・有効無効の設定と設定メニュー最下部への実行入口の依頼を実装し、追加依頼のJSONLも対象にした。正本 D:\PC\Python\regex_pad_project に直接反映。
- 新規：editor/auto_indent.py、tests/test_auto_indent.py、tests/indent_template_sample.fixture（添付single_before.txtの内容から回帰用として作成）、docs_jp/AUTO_INDENT.md。
- 更新：main.py、settings/settings_manager.py、dialogs/options_dialog.py、editor/edit_mode.py、editor/json_structure.py、editor/text_editor.py、dialogs/syntax_colors_widget.py、resources/app_text_ja.json、resources/app_text_en.json、本記録。
- オプションのフォントタブに有効・無効と1～8スペース（初期値2）を追加。TAB表示幅とは別設定。設定メニュー最下部のオートインデント実行は、JSON／JSONL／WordPress HTML／HTMLで使用し、選択時は選択範囲、未選択時は全体を対象にする。Enter・保存時の自動実行は追加していない。
- WordPress開始・終了ブロックとHTMLラッパーを二重に数えず、属性JSONや本文を再生成せず行頭の空白だけ変更。自己完結ブロック、動的コンテナー、HTML voidタグを考慮。コード・カスタムHTML・空白保持要素や混在テキスト内部は維持。HTML終了タグ省略は未対応。
- JSONは幅を指定して階層整形し、数値表記と文字列の内容を維持。選択時は完全なJSONノードが対象。重複キー・構文エラーは中止。JSONL/NDJSONは専用モードを追加し、1行1件のまま行内スペースを整形。全行を検証してから適用し、不正な行・空行では行列を表示して変更を中止。文字列のエスケープと数値表記は保持。JSONLの配色はJSON設定を共用。
- JSONLの左側ツリー、および表示を複数行に展開して保存時に1行化する編集モデルは未実装。ユーザーの「レコード間改行を二重にして表示を階層展開する」案には、改行の削除だけに頼らずレコード境界を保持する表示・保存分離の設計が必要と説明。今回のJSONL保存形式は1行1件のまま。
- 全体を検証してから範囲編集を1回のUndoにまとめる。Qt UTF-16位置は変更前の原文から境界だけを一度変換し、逆順適用する。構文不整合では本文を変更せず位置へ移動。上限は100万文字、スタック各100段、JSONL 2万件など。
- PASS：新規テスト33件。添付テンプレートは2スペース時90箇所を変更し、非行頭文字列・行数を保持、再実行は変更なし。保護領域、CRLF、日本語・絵文字、選択範囲、JSONL文字列・指数表記・Unicode行区切り文字、エラー時無変更、Undo/Redo、設定保存復元を検証。
- PASS：最終全体 `pytest tests -q --disable-warnings -k "not test_powershell_json_verification_agrees_with_spec_selection or none"` は1643 passed / 4 skipped / 2 deselected（44.11秒）。除外は既知のPowerShell stderr=None問題2件。Ruff全体、Pyright全体（0 errors / 0 warnings）、git diff --checkも正常。
- PASS：Qt offscreenで整形後の添付テンプレートと設定画面の描画を目視確認。
- UNVERIFIED：実画面でのIME・DPI・操作、WordPressへ保存後の再読込と表示検証、配布EXE。版番号変更・ビルド・commit/push・公開は行っていない。既存のリリース記録を保持して追記した。


### 目次・各装飾枠の中央配置（2026-12-13 JST）

- ユーザーのおかラボで目次・枠が左に寄る報告と修正依頼に対応。正本 D:\PC\Python\regex_pad_project の目次生成、辞書、枠生成、設定初期値を変更。
- 新規：editor/frame_layout.py、tests/test_frame_layout.py、docs_jp/CENTERED_FRAMES.md。
- 更新：editor/toc_builder.py、editor/wordpress_markdown_converter.py、main.py、settings/settings_manager.py、dictionaries/markdown_dict.json、dictionaries/wordpress_html_dict.json、dictionaries/paragraph_insert_dict.json、tests/test_html_transform.py、tests/test_options_dialog.py、tests/test_settings_manager.py、tests/test_tag_insert.py、tests/test_wordpress_markdown_converter.py、本記録。
- nav目次はblock/fit-content/max-width:100%/border-boxと左右auto余白、内部左寄せに変更。アンカー・目次リンク・階層の生成は維持。
- 12個の辞書テンプレート（Markdownの目次/リスト/案内/注意/警告、WordPressの4装飾枠とコード枠、段落挿入のコード枠/装飾枠）を内容幅で中央配置。背景色・文字色・枠線・カーソルと選択プレースホルダー・本文を保持。コード枠は空白と改行を維持して横スクロール。
- 設定反映型の枠とリスト枠変換は共通の外側CSS生成を使用。垂直余白を維持し、左右をautoで明示する。内部の文字配置は左。明示的なleft/right設定は左右余白で引き続き反映し、初期値と不正値のフォールバックはcenterに変更。保存済みの明示設定を読み込み時に勝手に移行する処理は追加していない。
- ユーザーの中央配置依頼に合わせ、現プロジェクトのconfig.jsonはframe_alignmentだけleftからcenterに変更。他項目が同一であることを確認し、変更前のコピーを D:/workspace/regexpad-config-before-centering.json に保持。プロジェクト外で使用中のEXEの設定・ファイル、公開済み記事は変更していない。
- PASS：全体1647 passed / 4 skipped / 2 deselected（46.14秒、既知のPowerShell stderr=None問題2件を除外）。その後、単独リスト変換のデフォルト内側スタイルにもborder-boxを補い、最終の関連38件を再実行して成功。Ruff全体、Pyright全体（0 errors / 0 warnings）、git diff --checkも正常。
- テストで12テンプレートの中央指定、目次の階層と内部左寄せ、初期中央配置、明示left/rightの保持、既存設定の尊重を確認。周辺の段落分割・タグ挿入・WordPress変換・設定テストも回帰対象。
- UNVERIFIED：実際のおかラボでのテーマCSSを含む描画、配布EXE。補助的なQtWebEngineによる実寸計測を試みたがプロセスが終了コード1で終了し、レイアウト実測は得られていないため合格扱いにしない。Windows実画面・ブラウザーでの最終確認が必要。
- 既存記事・以前のwp_html・外部アプリの生成物には遡及適用しない。旧configやユーザー辞書の持ち込み時は枠配置と優先辞書を確認する旨を文書化。ビルド・版番号変更・commit/push・公開は行っていない。


### JSONLのキー・値の空白整理／括弧配色／展開JSONからの復元（2026-12-13 JST）

- ユーザー選択：JSONLは1行1件を維持。さらに、通常のJSONや改行で展開した複数JSONを1行1件へ戻す独立操作を追加。ルート配列を要素別レコードへ自動分解しない。
- 正本 D:\PC\Python\regex_pad_project を直接変更。指定Python 3.12で検証。既存の目次・アンカー・Linter・WordPress変換には変更を加えていない。ユーザーの設定、作業中にステージされた変更を保持。
- JSONL整形：`{ "key": { "child": { "value": 1 } } }` の形へ空白を整理。文字列内容・キーのエスケープ・数値の元表記・レコード間改行・末尾改行を保持。空コンテナーは `{}` / `[]`。行選択・全行検証・1回Undoの既存契約を維持。
- JSON/JSONL配色：標準・鮮やか、明色/暗色背景それぞれの6階層色を明確化。同階層・対応括弧は同色、内側は別色（6段で循環）。トークン判定方式・本文は変更しない。白と#202124背景で各色コントラスト比4.5以上をテスト。
- 新操作：設定／JSON・JSONL右クリックの「JSON／展開JSONをJSONLに変換…」。全体を事前検証し、プレビューと件数の確認後に適用。各完全なJSON値を1件とし、区切りの空白・空行を許容。文字列・エスケープ・数値を保持。CRLF/LFと末尾改行を引き継ぐ。
- 変換の安全対策：不正構文・重複キー・非標準数値・区切りなし連結・100万文字／深さ100／2万レコード超過を拒否。キャンセル・読取専用・確認後の本文/タブ変更では適用しない。本文変更は1回Undo。編集モードのJSONL切替はUndo対象外。
- 保存：名前を付けて保存にJSON/JSONL/NDJSONを追加。変換した既存JSONは.jsonl名と形式を提案。変換自体は保存せず、元の保存先を変更しない。通常の上書き保存は従来どおり元の保存先を使うため、元ファイルを残す場合は名前を付けて保存が必要。
- 新規：editor/jsonl_conversion.py、dialogs/jsonl_conversion_dialog.py、tests/test_jsonl_conversion.py。
- 更新：editor/auto_indent.py、editor/json_structure.py、editor/syntax_colors.py、main.py、resources/app_text_ja.json、resources/app_text_en.json、tests/test_auto_indent.py、tests/test_syntax_colors.py、docs_jp/AUTO_INDENT.md、README.md、README_jp.md、docs/HOW_TO_USE.md、docs_jp/HOW_TO_USE_jp.md、本記録。
- PASS：関連92件（1.96秒）。全体 `pytest tests -q --disable-warnings --tb=short` は1702 passed（39.07秒）、除外・skipなし。全体Ruff成功、Pyright 0 errors / 0 warnings。git diff --check成功。日本語/英語リソースはJSON読込成功、既存の全翻訳値を保持。
- PASS：実ファイルへのJSONL保存・再読込（LF/CRLF、末尾改行有無）、変換の配列保持・複数レコード・異常時無変更・プレビューキャンセル・古い対象拒否・Save As・Undo/Redoを自動検証。
- PASS：config.jsonのSHA-256は作業前と一致。変更前コピーは一時フォルダー regexpad_jsonl_pairs_7lp35kz4 に保持。Qt offscreenで明色/暗色の描画画像を確認（実画面での操作確認ではない）。
- UNVERIFIED：Windows実画面のマウス操作・IME・DPI、ビルド後EXE。ビルド・版番号変更・commit/push・リリースは実施していない。
- 次段階：ユーザーがソース実行で確認後、必要に応じてユーザー側でEXEをビルドし、保存・再読込・配色を確認。JSONL専用ツリーや配列の複数レコード分割は今回の対象外。


### 正規表現ヘルプの実用表・OR/文書AND・単語全体・除外（2026-12-13 JST）

- ユーザー依頼：検索だけの例にも汎用的な置換文字列と置換結果を用意し、検索側と置換側の書き方・除外・単語全体を説明。追加指定の文書全体ANDと「- 」→「・」も収録。
- 正本 D:\PC\Python\regex_pad_project へ直接反映。作業開始時のgit状態はクリーン。既存の検索・置換エンジン、目次・Linter・変換処理は変更しない。指定のPython 3.12を使用。
- resources/regex_help_en.json、regex_help_ja.json：日英各36例を71例へ拡充。6区分に整理し、従来の検索のみ18例にも [\g<0>] 等と実結果を追加。空欄は削除とUnicode正規化の用途に限定し、画面で理由を明記。既存例に必要設定と除外値を追加。
- 検索/置換の違い：\d、\1、\g<0>、\g<1>、名前参照、$1/${name}/$$、改行/タブ、括弧がない参照エラー、/1の文字どおりの扱いを説明。バックスラッシュがフォントにより円記号形になることも説明。
- OR：正規表現ONの半角 | と、全角 ｜・正規表現OFFの半角 |・エスケープした \| を比較。入力を勝手に書き換えず、実際の動作を案内。
- AND：ユーザー選択に合わせ、文書全体で2つの語が改行・出現順を問わず存在する先読み式を収録。片方なし／NOT併用も結果付き。文書全体が一致・置換の対象であること、選択/表示範囲内をOFFにすること、まず検索/プレビューで確認することを明記。独自AND構文や暗黙の全角変換は導入していない。
- 単語全体：OFF/ONを対比。cat/cats/scatter/cat_1、日本語の猫/猫です/黒猫、正規表現の選択肢の例を収録。Unicode境界であり日本語の形態素解析ではない点、記号変換ではOFFにする点を説明。
- 除外8例：文字どおり・引用符・タグ属性・複数行コード・タグ後改行・一部重複による一致全体の保護・単語全体設定との関係・ゼロ幅が保護にならないことを説明。簡単な引用符/HTML式の適用限界も明記。
- 実務例：「- 」（半角ハイフン＋空白）→「・」を全出現箇所で行う正規表現OFFの例と、^([ \t]*)- / \g<1>・で行頭だけを変え字下げ・文中ハイフンを保持する例を追加。両方とも単語全体OFF。
- dialogs/regex_help_dialog.py：除外・必要設定列、区分フィルター、選択行の詳細、置換/除外の生の値をコピーするボタン、空欄理由ラベル、列幅上限とホバーヘルプ。ダブルクリック/挿入は従来どおり検索式だけ。本文や検索設定は自動変更しない。
- テスト更新：tests/test_regex_help_content.py、tests/test_regex_help_dialog.py。日英全例の実SearchEngine結果、意図したエラー、日英の対応、OR/AND/単語全体/箇条書き、表示・フィルター・言語切替・空欄の生値コピーを検証。
- 文書：docs/REGEX_SEARCH_REPLACE.md、docs_jp/REGEX_SEARCH_REPLACE.mdを新設。README.md、README_jp.md、docs/HOW_TO_USE.md、docs_jp/HOW_TO_USE_jp.mdから案内。
- PASS：全体 `pytest tests -q --disable-warnings --tb=short` は1710 passed（39.11秒）、除外・skipなし。その後の詳細表示の簡略化について関連101件を再実行し成功（1.05秒）。最終Ruff全体成功、Pyright 0 errors / 0 warnings。git diff --check成功。
- PASS：Qt offscreenで日本語フィルター/箇条書き例の描画画像を確認。config.jsonは変更前とSHA-256一致。変更前コピーは一時フォルダー regexpad_regex_help_vpg6kyjn に保持。
- UNVERIFIED：Windows実画面でのマウス/IME/DPI・配布EXE。ビルド、版番号変更、git add/commit/push、公開は実施していない。


### F8/F9の辞書読込エラー：起動中のフォルダー移動（2026-12-14 JST）

- ユーザー画像のparagraph_insert_dict.json読込エラーを調査。起動中PID 43872（開始2026-12-13 18:16:13）の実行元は D:/oka-lab/regex-pad_ver.1.10.0/regex-pad.exe。旧フォルダーには_internal/autosaveのみ残り、EXE・辞書は存在しない。
- 現在の配置は D:/oka-lab/Tools/regex-pad_Ver.1.10.0/。EXEと_internal/dictionaries/paragraph_insert_dict.jsonの存在を確認。起動後の移動により実行中プロセスが旧配置を参照し続けている状態と判断。
- PASS：指定Pythonで移動先辞書を実際に読み込み、insert_br=<br>（カーソル4）、insert_br_br=<br><br>（カーソル8）を確認。辞書はdist/regex-pad_Ver.1.10.0の同ファイルとバイト一致。SHA256 eb95cddec1c434f40547aff59c56360c588a1dabfafd141312f24d6ad6f73f40。
- 現行specのJSON収集とbuild.ps1の辞書コピー/SHA256検証も読取確認。この事象についてパッケージングやコードの変更は不要と判断し、変更していない。
- 対応：未保存の全タブを安全な保存先に保存して終了後、Tools配下の現在のEXEを起動し直すよう案内。未保存データ保護のため、こちらで終了・強制終了・再起動・ファイル移動は行っていない。
- UNVERIFIED：再起動後の実EXEでのF8/F9操作。ビルド・設定変更・commit/push・公開は未実施。本記録のみ追記。


#### 再起動後のユーザー実機確認（2026-12-14 JST）

- 原因確定：Regex-Padの起動中にアプリのフォルダーを移動したため、実行中プロセスが移動前の辞書パスを参照し続け、paragraph_insert_dict.jsonの読み込みに失敗していた。F8・F9に加え、同じ辞書から太字テンプレートを読むCtrl+Bでも同じエラーが発生した。選択状態や選択した本文が原因ではない。
- 対応：ユーザーが移動先 D:/oka-lab/Tools/regex-pad_Ver.1.10.0/regex-pad.exe から起動し直した。
- PASS（ユーザー実機確認）：再起動後、F8の<br>挿入、F9の<br><br>挿入、Ctrl+Bの太字化が正常に使えることをユーザーが確認・報告。直前の調査記録でUNVERIFIEDとしていた、再起動後の当該ショートカット動作について確認完了。
- 再発防止：フォルダー移動はRegex-Padを終了してから行い、移動先のEXEから起動する。今回の解消にコード・設定の変更や再ビルドは不要。
- 今回は本記録のみ追記。上記PASSはユーザーによる実EXEでの確認であり、Codexが実画面操作や自動テストを追加実行したものではない。


### 目次・枠生成に本文範囲用の外側divを追加（2026-12-14 JST）

- ユーザーが実際の記事で、外側を <div style="text-align: left; margin: 0.75em 0 1em 0;"> で囲むと目次・枠が本文範囲内へ収まることを確認。その形を生成テンプレートへ反映する明示依頼に対応。
- 正本 D:/PC/Python/regex_pad_project へ直接反映。作業開始時に変更済みだった本記録の既存内容を保持。設定ファイル・既存記事・ユーザー辞書・ビルド成果物は書き換えていない。
- editor/frame_layout.pyに共通の包み処理を追加。WordPressでは既存のwp:html開始/終了コメントの内側へ追加し、ブロック数を維持。先頭/末尾の空白、本文とプレースホルダーを保持し、同じ包みの重複追加を避ける。
- editor/toc_builder.py：目次nav全体を包む。見出しID/アンカー同期、リンク、階層、色、挿入位置を維持。
- dictionaries/markdown_dict.json、wordpress_html_dict.json、paragraph_insert_dict.json：12種類の目次/装飾/リスト/コード枠の生成テンプレートへ外側divだけを追加。変更前コピーとの比較で、包みを取り除くと全12テンプレートが元の文字列と完全一致し、それ以外のJSON値はすべて不変と確認。
- main.py：設定付き装飾枠では追加した最外側divと従来の配置・装飾要素を区別して生成。既存の中央/左/右設定、余白、内側の色・罫線・本文を保持。旧形式テンプレートにも挿入時に包みを追加。
- editor/wordpress_markdown_converter.py：リストから装飾枠への変換出力も同じ形で包み、行・項目番号・内容・既存設定を維持。
- テスト更新：tests/test_frame_layout.py、tests/test_tag_insert.py、tests/test_paragraph_splitter.py。外側div、12テンプレート、リンク/既存ID、WordPressコメント境界、プレースホルダー、配置、コード本文とカーソル位置を検証。
- 文書更新：README.md、README_jp.md、docs/HOW_TO_USE.md、docs_jp/HOW_TO_USE_jp.md、docs_jp/CENTERED_FRAMES.md、本記録。
- PASS：関連145件（3.86秒）。最終全体 `pytest tests -q --disable-warnings --tb=short` は1712 passed（39.80秒）、除外・skipなし。Ruff全体成功、Pyright 0 errors / 0 warnings。git diff --check成功。
- PASS：config.jsonは変更前とSHA-256一致。辞書JSONの全非対象値と、12テンプレートの内側内容が不変であることを独立比較。変更前コピーは一時フォルダー regexpad_frame_container_bu5k3_lm に保持。
- UNVERIFIED：変更後に生成する記事の実WordPressテーマでの表示、Windows実画面、再ビルド後EXE。本指定は幅そのものを制限するCSSではなく、テーマCSSを含む最終表示はユーザー確認が必要。ビルド・版番号変更・git add/commit/push・公開は行っていない。


### 装飾枠の3重divとCSSの重複を整理（2026-12-14 JST）

- ユーザー提示の生成結果で本文範囲div・配置div・装飾divが3重となり、上下margin、幅制約、文字配置が重なっていたため整理する依頼に対応。正本 D:/PC/Python/regex_pad_project を直接変更。
- 設定付き装飾枠とリストから枠への変換を2層へ統合。中間の配置divを廃止し、外側は設定された配置（text-align:left/center/right）と上下margin、内側は表示方式・幅・色・罫線・padding・本文を担当。上下marginは外側に1回だけ出力。
- 外側text-alignはinline系の枠の配置、内側text-align:leftは本文の配置という異なる役割。block/gridのwidth:100%、inline-block/inline-gridの最大幅と表示方式設定は保持。ユーザー設定の余白・背景色・文字色も保持。従来の余白の二重適用は解消するため、以前の過剰な上下余白は再現しない。
- 目次navと3辞書の12枠も、本文範囲用divを維持し、内側の上下marginを削除。左右autoの余白は内容幅の枠の中央配置用に保持。これらの本文左寄せは外側から継承するため重複指定を削除。
- リストの項目間margin、枠内padding、コードの改行・空白・横スクロール、目次の階層とリンク/IDは保持。WordPressのwp:htmlコメント境界は維持。
- ソース更新：editor/frame_layout.py、editor/toc_builder.py、editor/wordpress_markdown_converter.py、main.py。辞書更新：dictionaries/markdown_dict.json、dictionaries/wordpress_html_dict.json、dictionaries/paragraph_insert_dict.json。
- テスト更新：tests/test_frame_layout.py、tests/test_tag_insert.py、tests/test_wordpress_markdown_converter.py、tests/test_html_transform.py。3配置×4表示の12通りについて2層・上下marginの一元化・重複プロパティなし・本文とカーソル位置・ブロック境界を確認。設定付き包みの再適用で入れ子が増えないことも確認。
- 文書更新：README.md、README_jp.md、docs/HOW_TO_USE.md、docs_jp/HOW_TO_USE_jp.md、docs_jp/CENTERED_FRAMES.md、本記録。現行構造の説明に合わせて更新。
- PASS：関連164件（4.91秒）。全体 `pytest tests -q --disable-warnings --tb=short` は1725 passed（38.80秒）、除外・skipなし。最終Ruff全体成功、Pyright 0 errors / 0 warnings。git diff --check成功。
- PASS：変更前コピーとの独立比較で12テンプレートの変更はCSSのみ、本文・プレースホルダー・WordPressコメント・他JSON値は不変。保持対象CSS（色・罫線・padding・幅など）も不変。config.jsonは変更前とSHA-256一致。変更前コピーは一時フォルダー regexpad_frame_simplify_ffeqq_is に保持。
- 既存の記事や挿入済みの3層HTML、ユーザー辞書は自動変更しない。対象は今後の生成・挿入。UNVERIFIED：実WordPressテーマでの表示、Windows実画面、ビルド後EXE。ビルド・版番号変更・git add/commit/push・公開は行っていない。


### 2重div方式を継続する方針の確定（2026-12-14 JST）

- ユーザーが、width: fit-content; max-width: 100%; box-sizing: border-box; margin: 1.5em auto; を部分変更しても期待した効果がなかったと報告し、外側で枠の配置と余白、内側で装飾と本文の配置を受け持つ2重div方式の継続を選択。
- 方針：外側text-alignは枠の配置（左/中央/右）、内側text-align:leftは本文の左寄せ。上下の外側余白は外側で1回だけ指定。色・罫線・角丸・padding・表示方式・幅は内側で管理し、現在の2層構造を維持する。1つのdivへの統合やFlexboxへの変更は今回採用しない。
- README.md、README_jp.md、readme.txt、readme_jp.txtと本記録に、日英で同じ方針を追記。製品ルートの説明書が対象で、補助ツール・辞書・ヘルプリソースの専用README、バックアップやビルド済み成果物は変更しない。
- 今回は文書のみの更新。既存のコード・生成テンプレート・設定・記事・ユーザー辞書は変更しない。既存の記録と説明書の内容を保持し、追記内容のUTF-8読込とgit diff --checkを確認。コードテスト・ビルド・commit/push・公開は実施していない。


### 2026-12-18 JST 検索範囲再取得の検証と Markdown 表構造診断の実機確認

- PR #3（`fix/search-scope-reacquire`、マージコミット `c3eb071`）を `main` にマージ。Windows 正本で `git pull --ff-only origin main` による fast-forward を確認。既存ファイルの削除なし。選択範囲の再取得時に選択限定チェックを維持し、未確定の選択には自動ハイライトが追従する。検索・置換・明示的な再取得で範囲を固定し、連続置換では範囲を保持する。Codex の最終レビュー（`706fe02`）は新規指摘なし。
- Windows 正本（Python 3.12.10、`venv_txt_edit312`）で `python -m pytest tests/test_main_window_search.py tests/test_find_replace_dialog.py -v` は **133 passed（7.90秒）**。新規の順方向・逆方向の検索および全置換の4ケースも成功。検索・置換全操作の実画面での受け入れ確認と配布EXEの再ビルドは未確認。
- 全体の `python -m pytest tests` は **1755 passed / 3 failed / 2 warnings（40.11秒）**。バックアップを含む無指定の `python -m pytest` では旧バックアップ内の8件も失敗したため、以後は原則として `tests` を明示する。残る3件は今回の検索テストとは別に切り分ける。過去の版から存在したかは未確認。
  - `tests/test_build_packaging.py::test_powershell_json_verification_agrees_with_spec_selection[missing]` および `[corrupted]`：PowerShellの標準エラー読み取りで UTF-8 の UnicodeDecodeError、その結果 `stderr` が None となる。出力の文字コードと取得処理を調査する。
  - `tests/test_inline_color_preview.py::test_markdown_marker_swatch_opens_picker_and_changes_one_color`：期待する2個の色見本のうち、1個しか可視範囲から取得できなかった。表示幅・折り返し・可視範囲・実行環境を切り分ける。
- Markdown モードの異常系テスト：`@@@TABLE(style="...")` の直後に通常の文章 `s / t / u` を置き、文法チェックで59行目に次のエラーを実機確認した。

  ```text
  59行目: [エラー] grammar_check.kind.marker_table_structure @@@TABLE の表構造が不正です：@@@TABLE の直後に見出し行と区切り行が必要です。
  ```

- **正常確認済み**：表マーカーの挿入、不正な表構造のエラー検出、行番号と具体的な理由の表示。仕様上、`@@@TABLE` は直後のMarkdown表1つに適用され、`@@@END` は不要。囲みマーカーの終了規則は変更しない。
- **次回修正候補（表示・軽微）**：エラー分類の内部翻訳キー `grammar_check.kind.marker_table_structure` がそのまま表示される。日英の `resources/app_text_ja.json`、`resources/app_text_en.json` に当該キーがないことを確認。日本語は「表構造」、英語は「Table structure」を候補とする。併せて `grammar_check.kind.marker_style` 等、他の分類キーの不足も確認する。診断コード・重大度・行番号・判定ロジックは変更せず、日英の翻訳表示を検証する回帰テストを追加する。
- 今後の開発候補：単語完全一致の動作不良を独立して調査。CSS文字装飾機能と Frame Designer は別仕様書に基づき、段階的に実装する。Frame Designerの仕様書は利用者のローカルにあり、本記録では未実装として扱う。
- 本追記は文書のみ。コード、辞書、テスト、バージョン番号、配布物は変更しない。

### Linter：未閉じ引用符による連鎖誤診の改修方針（2026-12-20 JST）

- 発端：WordPress用HTMLの118行目で `<div style="... text-align: left;>` と記述し、`style` 属性末尾の `"` が欠落。次行の `<pre style="...">` まで属性として誤読され、「CSS宣言に `:` がない」「未登録の属性」「`</pre>` が開始タグなし」という連鎖警告が出た。
- 診断の優先順位：HTML開始タグと属性の引用符を構文解析し、未閉じ引用符とタグ終端を確定してから属性名・CSS宣言・タグ対応を検査する。引用符の内側の `>` はタグ終端とみなさず、次行の別タグを無条件に同一属性へ取り込まない。対象の先頭行・列と `"` の追加位置を示す。
- 期待する主診断：「118行目［エラー］`<div>` の `style` 属性を閉じる `"` がありません。`text-align: left;>` の `>` の前に `"` を追加してください。」。根本原因が未解決の範囲から派生したCSSのコロン不足、未登録属性、タグ数不一致は抑制し、別の独立した問題まで隠さない。
- 重複属性の診断は、同じ開始タグで `<div style="..." style="...">` のように属性名が繰り返された場合だけ「`style` 属性が二重定義です」とする。隣の `<pre>` が持つ `style` は重複と判定しない。構文が壊れて属性の所属を確定できない場合は辞書の「未登録」として報告しない。
- エディターの色分けも引用符の状態を次行へ伝え、未閉じの開始位置と影響範囲を視覚的に示す。Linterの診断位置と表示色の起点を一致させる。
- 検証：実例の118～121行で主診断1件と修正後の連鎖警告解消を確認。同一タグ内の重複属性、別タグの同名属性、正常な複数行属性、引用符内の `>`、WordPressコメント、`pre/code` 内の文字列、独立した後続エラーを回帰確認する。
- 現状：改修方針の記録のみ。Linter・色分けのコード変更と実機確認は未実施。


### Linter：未閉じ引用符による連鎖誤診の改修結果（2026-12-20 JST）

- 本体 `D:/PC/Python/regex_pad_project` を直接改修。開始時は `main`、HEAD `67835e1`、作業ツリーに差分なし。
- `html_attribute_quotes.py` に、Linterと構文色分けが共用する引用符の検出を追加。完全に閉じる開始タグを優先し、引用符内の `>` や正常な複数行属性を保持する。閉じ引用符が欠けて後続タグまで巻き込む場合は、次のマークアップを境界として挿入位置を推定する。
- `search/html_typo_lint.py` と `main.py` は、診断用の文字列だけに不足する区切りを補って解析を続ける。再現例では `div` の `style` を閉じる引用符の診断1件となり、後続の `pre` に起因する見かけ上のCSS・属性・タグ不整合は解消。独立したCSS・属性・タグ・リンクの診断は維持した。属性の二重定義は、同一開始タグ内で大文字・小文字を区別せず検出する。
- `editor/text_editor.py` は、診断の起点と同じ開き引用符から波線を表示し、後続タグで通常の色分けへ復帰する。`resources/app_text_ja.json` と `resources/app_text_en.json` に、対象タグ、属性、引用符と挿入位置を示すメッセージを追加した。
- `tests/test_html_typo_lint.py`、`tests/test_html_syntax_highlighter.py`、`tests/test_link_lint.py` に再現例、正常例、編集・Undo、日英表示、独立した診断の回帰テストを追加。`tests/test_local_structure_lint.py` の監視先を新しいLinterの入口へ追従させ、手動・保存前に実行する条件を検証した。
- PASS　指定の Python 3.12.10（`venv_txt_edit312`）で関連9ファイルは **540件通過**。全体Ruff、変更したPythonファイルのPyright、`git diff --check` は通過。
- FAIL（改修前から再現）　全体pytestは **1764件通過、1件失敗**。Markdownの色見本テストで2個のうち1個しか取得できない。改修前は1757件通過、同じ1件が失敗。全体Pyrightは `tests/test_tag_insert.py:388` の `None` の反復に関する型エラー1件。HEADのソースでも同じ型エラーを確認した。
- UNVERIFIED　Windowsの実画面での操作、実際のWordPress/Gutenbergでの表示、配布EXEでの動作。作業範囲はソース・テスト・作業記録への反映まで。


### Linter：引用符付きのコード本文を属性に取り込むケースの追加修正（2026-12-20 JST）

- 本体 `D:/PC/Python/regex_pad_project` の `main` を直接修正。開始時のHEADは `09a63a4`、作業ツリーに差分なし。
- Ver.1.11.4で報告された `<code style="…padding:0;>git … "名前"` を再現した。従来の復帰処理は、次のタグより先に本文の開き引用符が現れると、属性を閉じる引用符として読んでいた。
- `html_attribute_quotes.py` の共通検出で、開始タグ全体の解析に失敗し、タグ終端候補の後ろに引用符で囲まれた本文が見つかった場合に復帰する。正常に閉じる開始タグは従来どおり優先する。提示例では119行目222列目の `style` の開き引用符を起点とし、368列目の `>` の直前に `"` を挿入する診断1件を確認した。
- `tests/test_html_typo_lint.py`、`tests/test_html_syntax_highlighter.py` に、後続のコードタグ、引用符付きコマンド本文、修正済みの入力、属性値内の `>` を含む対照例の回帰テストを追加した。
- PASS　指定の Python 3.12.10（`venv_txt_edit312`）で関連543件、全体Ruff、変更ファイルのPyright、`git diff --check` が通過。
- FAIL（既知）　全体pytestは1767件通過・1件失敗。既存のMarkdown色見本テストで2個中1個しか取得できない。全体Pyrightは既存の `tests/test_tag_insert.py:388` の型エラー1件。
- UNVERIFIED　修正後のWindows実画面、WordPress/Gutenberg、配布EXE。作業範囲はソース・テスト・作業記録への反映まで。


### 起動引数からファイルを開く処理とプリセット既定パスの可搬性（2026-12-20 JST）

- 正本 `D:/PC/Python/regex_pad_project` の `main` で作業。開始時のHEADは `09a63a4`。先行するLinter修正の未コミット差分と、既存の配布フォルダー・設定・プリセットを保持した。
- `main.py` は初期化と未保存文書の復元のあと、起動引数のパスを「ファイル → 開く」と共通の読み込み処理へ渡す。複数のファイルはタブで開き、同じパスは復元済みタブを優先する。ファイルが開けたときに初期の空タブを片付ける。存在しないファイル、ディレクトリ、読み込み・デコードの失敗は日英リソースを使ってパスと原因を表示し、次の引数を処理する。相対パスは起動時の作業ディレクトリ基準。PowerShellでは例として `& '.\regex-pad.exe' 'D:\記事\作業 メモ.md'` と渡す。
- `macro_folder` の既定値は空文字列。実行時にEXEの隣の `macro/preset_json_files` として解決する。従来は設定の読み込み時に絶対パスへ変換し、設定保存時にその値を書き戻していた。`dist` のVer.1.11.3/1.11.4の展開済みフォルダーでは各自の絶対パスを確認し、同じ版のZIPでは既定値の空文字列を確認した。
- 設定に保存する値と、ダイアログに渡すフォルダーを分けた。既定で運用していれば設定保存後も空文字列を保持する。コピー先でその場所にあるプリセットを参照する。すでに明示された絶対パスは、現在の既定フォルダーと一致する場合も保存値を保持する。既存の設定は移行・書き換えの対象にしていない。
- `build.ps1` は `settings.release_defaults` で新しい配布用config.jsonを生成・検証する。既存配布用フォルダーとZIPには所定のプリセットディレクトリがあることも確認した。ビルド設定と仕様ファイルは変更なし。
- PASS　指定の Python 3.12.10（`venv_txt_edit312`）で関連202件。PowerShellから日本語と空白のあるMarkdownパスを渡して `main()` から開くことをQtオフスクリーンで確認した。全体Ruff、変更ファイルのPyright、`git diff --check` も通過。
- FAIL（既知）　全体pytestは1778件通過・1件失敗。失敗は既存のMarkdown色見本テスト。全体Pyrightには既存の `tests/test_tag_insert.py:388` の型エラー1件が残る。
- UNVERIFIED　修正を含む配布EXEとWindows実画面。今回の反映範囲はソース・テスト・作業記録。Windowsのファイル関連付けとレジストリの変更はなし。


### 枠囲みデザイナーの初期実装（2026-12-20 JST）

- 正本 `D:/PC/Python/regex_pad_project` の `main`（開始時 `082365c`、差分なし）で実装。添付仕様書、枠組み検証チェッカー、画面案を参照した。今回は新規枠の設計・出力・選択範囲への適用が対象。
- `編集 → 枠囲みデザイナー…` に、リサイズ可能な別ダイアログを追加。4辺の枠線、一括変更、太さスライダー、HEX入力と色選択、角丸・余白・寸法・配置・文字設定を用意した。設定からCSS・HTML・WP_HTMLを生成し、バージョン付きJSONのプリセットを保存・読み込みできる。プレビューは入力文とCSSを用いたQtの簡易表示で、ブラウザーやWordPressテーマとは表示が異なることがある。
- HTML/WP_HTMLは外側を配置、内側を装飾とする2重divを生成。既存 `wp:html` 内ではブロックコメントを追加せず、構造の境界をまたぐ選択は適用を止める。Markdownは既存の独自枠マーカー `@@@BOX`、`@@@INFO`、`@@@WARNING`、`@@@IMPORTANT`、`@@@ADVICE`、`@@@CAUTION` に対応する。本文のMarkdownを保持し、既存の共通マーカー文法で表せない設定は適用せず案内する。変換はwp-conv側で行う。
- 適用は元の文書・選択範囲を検査し、1回のUndo/Redoにまとめる。キャンセルとプレビュー用テキストの編集は元文書に影響しない。既存枠の直接編集・CSSの取り込みと宣言保全・ブラウザー相当のプレビューは後続範囲。
- 更新したファイルは `editor/frame_designer.py`、`dialogs/frame_design_dialog.py`、`main.py`、日英の `resources/app_text_*.json`、`tests/test_frame_designer.py`、本記録。
- PASS　指定のRegex-Pad環境で関連299件、全体Ruff、変更ファイルのPyright、`git diff --check`。wp-convの既存環境で生成した6種のマーカーを実際に変換し、左枠線の太さとMarkdownの太字が変換結果に反映されることを確認した。wp-convのソース変更なし。
- FAIL（既知）　全体pytestは1787件通過・既存のMarkdown色見本テスト1件失敗。全体Pyrightには `tests/test_tag_insert.py:388` の既知の型エラー1件が残る。
- UNVERIFIED　Windowsの実画面での受け入れ、配布EXE、実際のWordPressテーマ上の表示。ソースとテストへの反映まで。


### 枠囲みデザイナーで既存タグとMarkdown枠を編集（2026-12-20 JST）

- 正本 `D:/PC/Python/regex_pad_project` の `main` で作業。開始時のHEADは `082365c`。先行する新規枠作成の未コミット変更を保持し、同じデザイナーに既存枠の編集を追加した。
- `main.py` と `dialogs/frame_design_dialog.py` を更新。右クリックと「編集」メニューから、カーソル位置の既存枠を開ける。開始タグだけ、または開始から終了までの全体を選択して対象を指定できる。適用前に文書・リビジョン・選択位置を検証し、1回のUndoで戻せる。
- `editor/existing_frame.py` はHTMLをタグ単位で走査し、`nav`、`div`、`pre`、`section`、`article`、`aside`、`figure`、`blockquote` のインラインCSSを取り込む。外側の配置用divと内側の装飾用divを識別する。WordPressのコアブロックは保存形式を保護するため編集対象から外し、カスタムHTML内のタグに対応する。
- `editor/frame_style_edit.py` はCSSの優先度と宣言順を確認し、変更した値の置換か、必要な個別指定の追加を行う。本文、タグ名、属性、コメント、未知のCSS、および対象外の重複宣言を保持する。HTMLの文字参照と、CSSの引用符・関数内の区切りも考慮した。`editor/frame_designer.py` に横・縦スクロール、Flexの配置・折り返し、間隔、タブ幅を追加した。
- Markdownでは対応済みの独自 `@@@` 枠の開始行のstyleだけを編集する。枠の種類・本文・終了マーカーは保持する。コードフェンス内のサンプルを編集対象から除外し、更新後の開始行を既存の共通マーカー文法で検証する。編集した既存マーカーをwp-convで変換し、変更したpaddingと元の文字色・左枠線・本文が反映されることを確認した。
- 回帰テストは `tests/test_existing_frame.py`。対象の選び分け、`!important` と短縮形、属性・本文の保持、右クリックからの適用とUndoを確認。指定のPython環境で関連311件が通過。Ruff、変更ファイルのPyright、`git diff --check` も通過した。
- FAIL（既知）　全体pytestは1799件通過・既存のMarkdown色見本テスト1件失敗。全体Pyrightには `tests/test_tag_insert.py:388` の既知の型エラーが残った。
- UNVERIFIED　変更後のWindows実画面、配布EXE、実WordPressテーマ。プレビューはQtでの簡易表示。


### JSON文法チェックとwp-conv変換辞書の検査（2026-12-21 JST）

- 正本 `D:/PC/Python/regex_pad_project` の `main` で実装。開始時は `e1e5986`、差分なし。wp-convの辞書整理とは別のプロジェクト変更。
- JSON編集モードの `F7`（文法チェック）で、現在のタブの構文と重複キーを検査し、行番号を表示する。`editor/json_structure.py` の既存解析を再利用し、重複キーの位置を保持する。検査は読み取り専用で、保存前チェックの運用は従来どおり。
- wp-convの `standard_rules.json`、`standard_markers.json`、`replace_blocks.json`、`replace_tables.json`（旧名にも対応）には、必須キーと項目の型、`$ref` の未解決・循環参照、正規表現、ひな型の差し込み、表セルCSSのプロパティ重複を追加検査する。対応する出力辞書が手元にある場合は、ひな型への参照も照合する。辞書の変換関数を実行せず、基準定義は `resources/wp_conv_dictionary_schema.json` に保持する。
- 変更ファイルは `json_linter.py`、`editor/json_structure.py`、`editor/edit_mode.py`、`main.py`、日英の `resources/app_text_*.json`、辞書定義、`tests/test_json_linter.py`。
- PASS　指定のPython環境で関連153件、全体Ruff、変更ファイルのPyright、`git diff --check` が通過。wp-convの新しい辞書4件を実データで検査して診断0件。QtオフスクリーンのF7で未保存の変更を検査することを確認。
- FAIL（既知）　全体pytestは1803件通過・Markdown色見本テスト1件失敗。全体Pyrightは `tests/test_tag_insert.py:388` の既知の型エラー1件。
- UNVERIFIED　Regex-Padの配布EXEとWindowsの実画面。


### Markdown色見本とマーカー挿入のテスト修正（2026-12-21 JST）

- 正本 `D:/PC/Python/regex_pad_project` で、JSON Linterの未コミット変更を保持して作業した。
- `tests/test_inline_color_preview.py` は色見本2個の同時表示を要求せず、表示中の色見本を1個クリックして、選んだ色だけが確定後に変わることを確認する。
- `tests/test_tag_insert.py` は、挿入した `@@@TABLE` を解析できたことを明示的に確認してから戻り値を分解する。`parse_marker()` は通常行に `None`、有効なマーカーに名前と属性を返す従来の仕様を保持する。
- PASS　指定のPython環境で関連90件、全体pytest 1804件、全体Ruff、全体Pyright（エラー・警告0件）、`git diff --check`。Windows実画面と配布EXEは未確認。


### HTMLタグ挿入にキー入力と意味付きインライン要素を追加（2026-12-21 JST）

- `dictionaries/html_dict.json`、`editor/tag_insert.py`、日英の `resources/app_text_*.json` を更新。「タグ挿入 → HTML → コード」に `kbd`、`samp`、`var`、「テキスト」に `abbr`、`sub`、`sup` を追加した。既存のHTMLグループはWP_HTML編集時にも使用できる。
- 選択文字をタグで囲み、未選択時はタグ内に入力できる。`abbr` は正式名称を入力する `title` 属性へカーソルを置く。
- `tests/test_tag_insert.py` で6タグのテンプレート・分類・カーソル位置と、WP_HTML段落で右クリックから `kbd` を適用し、1回のUndoで戻せることを確認した。6タグを含むカスタムHTMLのLinter診断は0件。
- PASS　指定のPython環境で関連380件、全体pytest 1811件、全体Ruff、全体Pyright（エラー・警告0件）、`git diff --check`。配布EXEと実WordPressでの表示は未確認。


### 描画・追跡の冒頭ジャンプと枠デザイナーの寸法プレビュー修正（2026-12-23 JST）

- ユーザー提供の1,355行のWP_HTML原稿で、コード欄を約1301行目へスクロールすると簡易描画が冒頭へ飛ぶ現象をQt 6.11.2のオフスクリーン環境で再現した。空の区切り線用divの目印がQtの描画上で先頭位置になり、`scrollToAnchor()` がプレビューを先頭へ動かしていた。
- `dialogs/heading_trace_dialog.py`：先頭への誤移動を検出し、その描画で使えない目印を記録して直前の有効な目印へ戻す。再描画後も使える目印がない場合は直前のスクロール位置を保持する。実原稿の約1295～1321行で再現していたジャンプが解消し、通常の段落追跡も維持した。
- `dialogs/frame_design_dialog.py`：Qtの簡易描画は表セルのCSS `width`・`height` を寸法として採用しないため、プレビュー用の表の幅・高さに有効な入力値を明示的に設定する。`px`・`em`・`rem`・`%` と寸法の最小・最大指定をプレビューへ反映する。出力されるHTML/CSSと適用時の編集動作は従来どおり。Qtの簡易描画であり、テーマのCSSやブラウザー固有の寸法計算は再現しない。
- `regex-pad.spec` と `build.ps1`：変更モジュールは `main.py` から静的に参照され、新規の動的import・配布リソース・依存パッケージはない。PyInstallerの収集設定を追加する必要はないと確認した。EXEビルドとWindows実機確認はユーザー側の再ビルド時に行う。
- PASS：関連するGUI・既存枠・specの40テスト、Ruff（変更Pythonファイル）、`git diff --check`。PowerShellを呼ぶビルド補助テストはこのLinux環境にPowerShell 7がなく実行不可。Windowsでの実画面と配布EXEは未確認。

### マーカーJSONを本文と同じフォルダへ保存（2026-12-25 JST）

- マーカーの保存先を `marker/本文名.json` から `本文名.marker.json` に変更する。拡張子を含む本文名を使い、`台本.txt` と `台本.md` を区別する。マーカーのない文書にはJSONを作らず、最後のマーカーの削除後には対応JSONを削除する。
- 既存JSONの自動移行・探索は行わない。外部変更の検出時は従来どおり復元を停止する。別名保存時の既存ファイルや、読み込み後に別の操作で作成・変更されたJSONを上書き・削除しない。
- `regex-pad.spec`、`build.ps1`、`.gitignore` は新しい `*.marker.json` を除外する。リソースコピーの経路も含め、マーカーJSONの配布物への混入を防ぐ。
- Qtオフスクリーンでマーカーの追加・保存・復元・削除、別名保存、別ファイルと外部変更、specの除外を確認した。Windows実画面とPowerShellビルドは未確認。

### マーカーJSONに選択文字列を記録（2026-12-25 JST）

- 各マーカーに `text` を追加し、保存時の選択文字列を記録する。複数行と絵文字を含む場合も確認した。既存の `text` がないJSONはそのまま読み込め、次の保存時に選択文字列を追加する。
- 本文を外部で変更した場合の自動再関連付け・修復画面は未実装。選択文字列がJSONに含まれるため、本文と同様に取り扱う。
- マーカー関連7テストが通過。Windows実画面は未確認。

### マーカー修復ウィンドウ（2026-12-25 JST）

- 右クリックメニューから修復画面を開く。保存された文字列と色を疑似XML形式で表示し、現在の本文から範囲を手動で再指定する。色は元の色を初期表示し、変更も可能。削除された文字列も残し、明示的な操作で項目を削除できる。
- 全項目の再指定または削除を確認するまでJSONを更新しない。未保存本文や外部で変化した本文・JSONでは適用を中止する。旧形式の文字列がない項目も手動で指定できる。画面を閉じると未適用の修復は破棄する。
- 新しい画面は `main.py` から静的importされ、翻訳文字列は既存 `resources` に含まれるため、`regex-pad.spec` と `build.ps1` に追加設定は不要と確認した。
- 関連テストとPython構文を確認。Windows実機での操作とPowerShellによるビルドは未実施。
- レビュー対応：Qtによる空白・改行の正規化を本文比較に反映し、ノーブレークスペースやUnicode改行を含む本文を誤って変更済みと判定しない。修復画面を開いた後の外部変更は引き続き元のファイルのバイト列で検出する。

### 枠デザイナーのプレビュー更新が繰り返される問題（2026-12-25 JST）

- 既存枠で長い1行の本文をプレビューし、枠線の太さを操作すると、スクロールバーに伴うリサイズからプレビュー再構築が繰り返される問題をQtオフスクリーン環境で再現した。回帰テストでは修正前に350msで62回更新した。
- リサイズ通知を単一タイマーでまとめ、最終的な表示領域の寸法が変わらない場合は再構築しない。既存枠と新規枠のプレビュー、実際の領域変更に対する寸法追従を関連テストで確認した。
- ユーザーがWindows版で報告したフリーズと同一原因かは、実機で再確認する。既存ファイルの内容、PySide6、Windowsの表示設定による違いも未確認。
- 同じPRで枠デザイナーの診断ログを追加。画面の開始・完了、太さ欄のクリック、太さ変更・リサイズ時の更新開始／完了、HTML描画・寸法設定の境界、例外の種類をJSONLへ記録する。連続更新は間引き、リサイズ回数は節目のみ記録する。本文・選択文字列・CSS・編集中のファイルパス・例外メッセージを診断内容に含めない。既存Loggerの共通項目には実行コードのパスが含まれる場合がある。処理が完全に停止した場合、その時点以降のログは記録できない。

### 脆弱性対策 RP-01：簡易WordPressプレビューの部分安全化（2026-12-25 JST）

- 静的プレビューHTMLの先頭へCSPを付け、外部画像・CSS・フォント・通信、スクリプト、iframe、オブジェクト、フォーム送信を既定で制限する。外部URL自体は保持し、ローカル資材から埋め込んだdata画像・CSSとインライン装飾を維持する。メタ自動転送を除去する。
- 外部画像や埋め込み動画が簡易版で表示されない場合がある。リンクの手動移動、外部資材の個別許可、本格版ライブプレビューは今回の改修範囲外。全ての問題を解消したものではない。
- 関連30テストとRuffが通過。Qt WebEngineの隔離テストで外部画像・CSS・iframe・objectの要求が発生しないことと埋め込み画像・文字・CSSが表示されることを確認した。Windowsのブラウザーと配布EXEは未確認。


### 優先順位文書に沿った改修・正本での検証（2026-12-26 JST）

- `AGENTS.md` と `REGEX_PAD_RENOVATION_優先順位.md` を参照し、正本 `D:\PC\Python\regex_pad_project` を直接改修。作業前からある文書の削除・未追跡状態は保持した。別worktreeからの転送はないため、転送ファイル間のSHA-256一致確認は対象外。
- 優先1: 別ウィンドウへの移動時に未保存マーカー・範囲・色・競合検知状態を引き継ぐ。JSON保存失敗を本文保存成功と区別し、保存待ちを保持。閉じる前の再保存と、保存待ちの再読み込み・バックアップ復元の拒否を追加。新規台本の保存キャンセル、別ウィンドウによる競合、ファイルとJSONの同時移動も検証した。
- 優先2～6: 既存の枠デザイナー再描画抑制・診断ログ、ルーラー共通幅と9pt文字、引用符診断、静的プレビュー制限、マーカー修復を順に確認・回帰検証。枠テストのリサイズ待機、関連型注釈・importと未使用Ruff抑制を修正した。
- 優先7: 表示オプションに半角 `0`・全角 `あ`・論理ピクセルの基準幅を追加。目盛り・ガイド線・折返しで共有し、設定の保存・再起動・新規タブへ反映。旧設定・不正値は半角基準。幅入力は1～10,000。文字列の文字数とは区別する。
- PASS: 指定Python `D:\Dev\venvs\venv_txt_edit312\Scripts\python.exe` の `-m pytest -q` は最終1855件通過（63.03秒、Qt offscreen）。`-m ruff check .` 全件通過。`-m pyright` はエラー・警告0件。`git diff --check` 通過（既存ruler.pyのCRLF→LF予告あり、空白エラーなし）。
- PASS: `QT_SCALE_FACTOR=1.25` および `1.5` で `tests/test_ruler_layout.py tests/test_ruler_width_modes.py` が各81件通過。これはQt offscreen検証であり、Windows表示設定や実モニター間移動の受入とは区別する。
- PASS: `node --test tests/wordpress_preview_theme.test.mjs tests/wordpress_preview_boot_cache.test.mjs` は4件通過。新規の依存取得・更新は行っていない。
- UNVERIFIED: 報告時と同じ台本でのフリーズ再現操作と診断ログ照合、Windows実画面・ブラウザーでの通信観察、IME操作、実モニター間DPI変更、配布EXE。ビルド・コミット・push・PR・リリースは未実施。
- 制約: 外部改名へのJSON自動追従、修復画面での改名対応、異常終了時の未保存マーカー復旧は未実装。外部改名のJSONは上書きせず保護する。脆弱性対策表RP-01～06の最新依存関係調査は別途必要。速度改善の測定・主張はしない。
- 変更ファイル一覧、各順位のPASS/UNVERIFIED、互換性と残課題は `REGEX_PAD_RENOVATION_STATUS.md`、操作説明は `README.md` に記録した。


### 外部改名追従・未保存マーカーの異常終了復旧とVer.1.14.2配布文書（2026-12-26 JST）

- 正本 `D:\PC\Python\regex_pad_project` で、前回の未コミット変更を保持して追加改修した。最初に同一フォルダー内の改名追従、次にマーカー復旧を実装し、その後のユーザー依頼により配布文書をVer.1.14.2向けに更新した。
- `editor/script_markers.py`、`main.py`、`dialogs/marker_repair_dialog.py`: ファイル識別情報と保存時本文で同一フォルダー内の外部改名を照合。本文のみ・本文とJSONの同時改名・開いたままの改名に対応。旧名が別ファイルに再利用された場合や候補の重複・コピー・外部本文変更では自動保存を拒否する。新名JSONは排他的に作成し、旧JSONを保持。識別情報のない旧形式は自動推測せず、原本を残したコピーを修復画面で明示的に再指定できる。
- `fileio/unsaved_backup_manager.py`、上記マーカー管理とmain: 復旧形式version 3へ、範囲・色・削除・本文ハッシュ・元JSONバイト列・元本文照合情報を追加。旧形式は読込互換。マーカーだけの保存待ちも復旧対象。マーカー操作前後と既存の本文編集イベント・バックアップ機構で記録し、新しい定期タイマーは追加しない。
- 復旧記録はウィンドウ別の `autosave/sessions/session-<window-id>.json` とし、QLockFileで使用中を判定。別ウィンドウの記録を消さず、異常終了した複数ウィンドウを起動時にまとめてタブへ復旧する。チェックポイントをflush/fsyncして置換し、新しい記録が保存できた後も旧記録を `sessions/recovered/` に保持。所有者のない旧バックアップも互換ファイル更新前に保全する。
- 復旧時は元本文・JSONを書き換えない。保存前に元本文・JSONの外部変更を照合して拒否し、別名保存を可能にする。不正な範囲・絵文字のサロゲート途中・色・対象・base64等は適用せず、本文と元の復旧ペイロードを保持。別名本文保存後のJSON失敗でも範囲を復旧できることを確認した。
- 追加テスト: `tests/test_marker_rename.py`、`tests/test_marker_recovery.py`。更新: `tests/test_marker_transfer.py`。実際の子プロセスを `os._exit(37)` で終了し、1・2ウィンドウ分の日本語・絵文字・マーカーの再起動復旧を確認。移行先JSONの同時作成、元名の再利用、JSON競合、チェックポイント失敗時の保持も確認した。
- 配布文書: `readme.txt`、`readme_jp.txt`、新規 `howtouse.txt` / `howtouse_jp.txt`、`LICENSE.txt`、`SOURCE_CODE.md`、`README.md` / `README_jp.md`、日英 `HOW_TO_USE`、`release_notes_draft.md` をVer.1.14.2向けに更新。Git remoteで確認したリポジトリURLへ統一。GPLの `LICENSE` と第三者原文の変更はない。
- `build.ps1` は使い方テキスト2点のコピー対象だけを追加。`tests/test_build_packaging.py` の仮フォルダー検証も更新。PyInstaller・build.ps1全体は実行していない。既存distやZIPは更新しない。
- PASS: 指定 `D:\Dev\venvs\venv_txt_edit312\Scripts\python.exe -m pytest -q` は最終1,881件通過（68.81秒、Qt offscreen）。`-m ruff check .` 全件通過。`-m pyright` エラー・警告0件。関連検証52件も通過。`git diff --check` 通過（CRLF→LF予告のみ）。
- PASS: 実際の正本を入力に `Copy-ReleaseDocumentation` 関数のみを一時フォルダーで実行。readme2点、howtouse2点、LICENSE、LICENSE.txt、SOURCE_CODE、README2点、詳細ガイド2点、リリースノートの計12点について、コピー元・先のSHA-256一致を確認した。
- UNVERIFIED: 配布EXE、実画面での操作、実電源断・ストレージ障害。自動追従は同一フォルダー内の確実な照合に限定し、別フォルダーへの移動は自動推測しない。復旧対象は最後に保存できた記録。ビルド・コミット・push・PR・タグ・Release作成は未実施。変更一覧と制約は `REGEX_PAD_RENOVATION_STATUS.md` に更新した.


### regex-pad.spec / build.ps1 の収録漏れ再点検（2026-12-26 JST）

- 正本 `D:\PC\Python\regex_pad_project` を点検。既存の未コミット変更・文書の追加削除状態は保持した。新しいマーカー復旧等のモジュールは通常のimportで到達し、QLockFileは既存のQtCoreに含まれるためhidden import追加は不要と判断した。
- `regex-pad.spec`: 直接実行時にはbuild.ps1の文書コピーが行われない漏れを修正。COLLECT出力へREADME・howtouse日英・LICENSE/説明・SOURCE_CODE・日英詳細ガイド・第三者通知等をコピーする。全コピー元を事前確認し、コピー後SHA-256一致を検証。runtimeデータの_internal配置は維持する。
- `build.ps1`: resources / dictionaries / assetsのJSON以外のHTML・CSS・JS・MJS・画像・フォント等も検証するAssert-ResourceFilesCopiedを追加。対象が欠落・不一致ならビルドを失敗させる。マーカーJSONやマーカーバックアップの除外条件は維持する。
- `tests/test_build_packaging.py` / `tests/test_pyinstaller_spec.py`: 非JSONの欠落・破損検知、マーカー除外、両経路の文書一覧一致、必須文書欠落時の事前停止、実spec全体をビルダーのスタブで実行した文書配置とruntimeデータ収録を確認するテストを追加した。
- PASS: 実際の正本を入力にspecのデータ選択を実行し、静的リソース63点を収録確認。選択先は重複を除く402箇所。resources / dictionaries / assetsのコピー関数と検証関数だけを一時フォルダーへ実行し、SHA-256一致を確認した。
- PASS: specとPowerShellの実配布文書コピー結果40ファイルがSHA-256一致。既存のWordPressランタイムを `-m preview.package_runtime --verify --runtime-root runtime/wordpress-preview` で検証し234ファイルを確認。資材の取得・更新は行っていない。
- PASS: 指定Python環境の関連pytest44件、全件pytest1,895件（76.48秒、Qt offscreen）、全件Ruff、Pyright（エラー・警告0件）、git diff --check。CRLF→LFの予告のみで空白エラーはない。
- UNVERIFIED: 実際のEXEビルド・配布EXEでの起動とGUI操作。PyInstallerやbuild.ps1のトップレベルを実行せず、既存dist・EXE・ZIPは変更していない。コミット・push・PR・リリースも未実施。詳細はREGEX_PAD_RENOVATION_STATUS.mdに追記した。


### 枠デザイナーの角丸・ホバーヒントとMarkdownメニュー優先順（2026-12-26 JST）

- 正本 `D:\PC\Python\regex_pad_project` を直接改修。画像では生成CSSにborder-radiusが既に含まれており、Qtの簡易プレビューだけが角丸を描画していないことを確認した。
- `dialogs/frame_preview.py` を追加し、既存のQTextDocumentによる文字レイアウト・選択・スクロールを使いながら、背景・四辺の線・角丸をQPainterで描画する。Qtの単一セル表が返す本文原点とpadding/borderの差を補正。1～4値、px/em/rem/%、重なり合う半径の縮小、0と空欄、実線・破線・点線・二重線・辺別設定を扱う。複雑なCSSレイアウトや最終WordPress表示の完全再現はしない。
- `dialogs/frame_design_dialog.py` はプレビュー用の背景・線だけを透明にして上記描画と組み合わせる。実際に生成・適用するCSS/HTML/WP_HTML/Markdown、本文・選択範囲の扱いは維持。新しいタイマーや依存ライブラリは追加しない。
- `resources/app_text_ja.json` / `app_text_en.json` に全項目の短い説明と入力規則・単位のヒントを追加。項目ラベル・入力欄・選択欄・辺別の太さ/線種/色・各ボタンへ設定。pxのみの枠線、%を受け付けないletter-spacing/tab-size、単位なし倍率のline-height、font-sizeのpt非対応などを既存validatorに合わせて案内する。
- 追加依頼に対応し、`main.py` の共通カテゴリメニュー生成でMarkdownの@@@マーカーだけを先頭（テキストの上）へ移動。辞書やテンプレートは変更せず、ほかのカテゴリの相対順とマーカー内9項目を保持。コンテキストとメニューバー双方へ適用される。
- テスト: 新規 `tests/test_frame_preview.py`、更新 `tests/test_tag_insert.py`。角丸指定0/35px/2em/2rem/25%の実ピクセル、角別半径、描画原点と内側余白、選択・スクロール、日英ヒントの欠落、メニュー順・重複なしと既存の挿入動作を確認した。`howtouse.txt` / `howtouse_jp.txt` に操作説明を追記。
- PASS: 指定Pythonの全件pytest1,908件（最終78.80秒、Qt offscreen）。関連127件、Qt150%相当の角丸・枠デザイナー25件、変更PythonファイルのRuff、全件Pyright（エラー・警告0件）、git diff --check。
- FAIL（既存・今回未変更）: 全件Ruffは `editor/tag_insert.py:2` の未使用 `# ruff: noqa: E501` によるRUF100が1件。変更ファイルのRuffは通過し、この無関係な既存ファイルは変更していない。
- UNVERIFIED: 実際のWindows画面でのポインター操作、WordPress本番テーマ、配布EXE。Qt offscreenの描画画像は確認したが、通常デスクトップ上の受入とは区別する。新モジュールは通常import、追加文言は既存JSON内なのでspec/buildの変更は不要。EXEビルド・コミット・push・公開は行っていない。


### 脆弱性対策チェックリストの進捗整理（2026-12-26 JST）

- ユーザー指定の `脆弱性対策.md` を、現ソース・テスト・本会話での監査結果と照合して更新。確認時のHEADは `d12a2e151bb05e044384c2441e048552ade4b900`。初版の調査コミットはそのまま保持した。
- 実装・確認済みの範囲28項目を[x]にし、未完了49項目は[ ]のまま保持。複合項目は、静的版CSPとテーマ版、npmロック固定/手動auditとビルド時自動audit、現EXEの版確認と更新後再ビルドなどを分けた。監査実施と脆弱性解消を区別する凡例も追加した。
- 指定Python 3.12.10、Windows 11、Qt 6.11.2、実環境57パッケージの一覧を文書に記録。前回のnpm audit 0件、pip-auditのPillow 43件、同梱版の読み取り結果も、対象・制約・未修正状態を明示して記録した。
- PASS: 指定Pythonで `tests/test_static_snapshot.py tests/test_wordpress_preview.py tests/test_link_checker.py tests/test_module_cleaner.py tests/test_cleanup_inventory.py tests/test_file_manager.py tests/test_file_backup_manager.py tests/test_unsaved_backup_manager.py tests/test_marker_recovery.py` の121件（13.10秒）、`tests/test_macro_json_io.py` の7件（0.77秒）を再確認。Qt offscreen・一時フォルダー・モック/ローカルHTTPによる検証で、実利用者データの削除や外部サービスの攻撃検証は行っていない。
- 全件pytest1,908件は当日の既存実施記録として引用。文書だけの更新のため、全件pytest/Ruff/Pyrightやネットワーク依存監査を再実行済みとは記載していない。未完了の依存更新・別venv検証・Bandit・CI・再ビルド・実画面受入は未チェックのまま。
- 今回の変更は指定文書とSCRIPT_STEPS.mdのみ。対象文書は既存.gitignoreで除外されているため、除外設定を変えず正本のローカルファイルを直接更新した。ソース・依存・EXE・Git履歴は変更していない。
