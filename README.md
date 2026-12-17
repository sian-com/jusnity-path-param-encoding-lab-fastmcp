# jusnity-path-param-encoding-lab-fastmcp

Python パッケージ FastMCP のセキュリティアドバイザリ「[SSRF & Path Traversal Vulnerability in FastMCP OpenAPI Provider](https://github.com/PrefectHQ/fastmcp/security/advisories/GHSA-vv7q-7jx5-f767)」（GHSA-vv7q-7jx5-f767、CVE-2026-32871）で公表された構造、つまり **OpenAPI の仕様から道具（tool）を作るブリッジが、パスパラメーターの値を URL エンコードせずにテンプレートへ差し込んでいたため、値の中の `../` や `?` が経路の区切りとして働き、仕様に無いバックエンドの経路へ、ブリッジの認証情報を付けたまま届く**という構造を、ローカル環境（`127.0.0.1`）だけで再現・修正演習できる非公式の学習用リポジトリです。

解説記事（公式発表の整理・多層対策・AIエージェント修正実測）：[パスパラメーターのエンコード不備｜Docker公開ラボ（Jusnity）](https://jusnity.shian.space/blog/path-param-encoding-lab-fastmcp/)

> **重要な注意・利用境界（必ず確認してください）**
>
> - 本教材は株式会社志庵（Jusnity）が作成した**非公式の架空データ教材**です。FastMCP の開発元（Prefect）と提携・認定・公式の関係はありません。製品のパッケージやソースファイルは同梱していません。動くのは、教材用に書いた最小のブリッジと社内 API（どちらも FastAPI）だけです。ただし `bridge/urlbuild.py` の `build_url()` にある値の差し込みと `urljoin` の組み立ては、公開された修正差分で分かる**修正前の形にならって書いた**もので、式と関数名が製品の修正前のコードとほぼ同じです。それ以外の道具の名前・経路・ファイル構成は教材用の創作で、製品とは対応しません。
> - 本件は製品の脆弱性の公表です。公表資料に、悪用や被害の発生の記載はありません（CISA の SSVC の評価は「Exploitation: poc」で、実際の悪用が確認されたことを示す「active」ではありません）。本教材は被害事案の再現ではなく、脆弱性の構造を学ぶためのものです。
> - アドバイザリの概念実証コードは写していません。再現スクリプトは、決まった値を1つずつ送り、止まるべき要求が止まらないこと（境界の確認の欠如）だけを確かめます。管理用の削除はスタブで、呼ばれたことを記録するだけです。会員の行は消しません。
> - 第三者が管理するシステムや、実在の FastMCP・社内 API の環境へ検証スクリプトや特殊なリクエストを実行しないでください。実在する個人情報・社内文書・認証情報を投入しないでください。
> - 教材用のデモ資格情報（固定のトークン）を含む意図的な脆弱環境です。インターネットへ公開したり、本番・社内システムへ流用したりしないでください。
> - **隔離条件**：共有ネットワーク（社内LAN・公衆Wi-Fiなど）に接続された端末で実行する場合は **Docker Engine 28.0.0 以降**を推奨します（28.0.0 未満では、`127.0.0.1` にバインドした公開ポートへ同じ L2 セグメントの他端末から到達できる場合があるため、旧版では隔離された演習環境でのみ実行してください）。起動中は不審な外部サイトをブラウザで閲覧しないでください。演習を終えたら必ず `docker compose down -v` でコンテナとボリュームを削除してください。

## 公式発表（一次資料）

| 資料 | 発行元 | 日付（UTC） |
|---|---|---|
| [セキュリティアドバイザリ GHSA-vv7q-7jx5-f767](https://github.com/PrefectHQ/fastmcp/security/advisories/GHSA-vv7q-7jx5-f767) | 開発元の公式リポジトリ（`PrefectHQ/fastmcp`） | 2026年3月31日（公開） |
| [修正の PR #3507](https://github.com/PrefectHQ/fastmcp/pull/3507)・[修正コミット 40bdfb6b](https://github.com/PrefectHQ/fastmcp/commit/40bdfb6b1de0ce30609ee9ba5bb95ecd04a9fb71) | 開発元の公式リポジトリ | 2026年3月15日（マージ） |
| [リリース v3.2.0](https://github.com/PrefectHQ/fastmcp/releases/tag/v3.2.0) | 開発元の公式リポジトリ | 2026年3月30日（公開） |
| [GitHub Advisory Database の項目](https://github.com/advisories/GHSA-vv7q-7jx5-f767) | GitHub | 2026年3月31日（掲載） |
| [CVE-2026-32871](https://www.cve.org/CVERecord?id=CVE-2026-32871) | CVE Program（CNA は GitHub） | 2026年4月2日（公開） |
| [後続のアドバイザリ GHSA-99xm-8q53-5c8p（`..` の扱い。本件の修正が不完全だったとするもの）](https://github.com/PrefectHQ/fastmcp/security/advisories/GHSA-99xm-8q53-5c8p) | 開発元の公式リポジトリ | 2026年10月16日（公開） |
| [後続のアドバイザリ GHSA-cvh9-vvj6-7pf6（エンコードしたスラッシュ）](https://github.com/PrefectHQ/fastmcp/security/advisories/GHSA-cvh9-vvj6-7pf6) | 開発元の公式リポジトリ | 2026年12月15日（公開） |

本件の影響を受ける版は `3.2.0` より前、修正版は `3.2.0` です（分類は CWE-918）。ただし `3.2.0` の修正は後に不完全だったと公表されました。値が `.` や `..`（パーセントエンコードした形を含む）のときに要求を送る前に失敗させる修正が `4.1.0` と `3.4.9` に、スラッシュを含む値を拒否する修正が `4.2.10` と `3.4.16` に入っています（2026年12月17日時点の公式リポジトリの記載）。

## 公開している内容（演習用）

このリポジトリで公開しているのは `main` ブランチだけです。解答は含みません。

| 含まれるもの | 中身 | 用途 |
|---|---|---|
| 脆弱な構成（`bridge/`・`backend/`・`docker-compose.yml`） | 欠陥を意図的に残した教材用のブリッジと架空の社内 API | 人またはAIエージェントによる多層修正の練習 |
| `./scripts/reproduce.sh` | 欠陥の再現スクリプト | 修正前の構成で、4つの観点の欠陥が実際に起きることの確認 |
| `./scripts/verify_basic.sh` | 基本仕様チェック | 正常系が壊れていないことと、代表的な攻撃（`reproduce.sh` で再現する、パスパラメーターの値による経路の逸脱と、仕様書に無い操作の取り次ぎ）が遮断されることの確認 |

`./scripts/verify_basic.sh` は、初期状態の `main` では代表的な攻撃が通るため**失敗（非0終了）します**。修正後に、正常系を保ったまま代表的な攻撃を遮断できていれば成功します。基本仕様チェックは外部からの HTTP だけを使うもので、4つの観点すべての修正を層ごとに確かめるものではありません。

**多層の修正例の差分（`.patch`）と、層ごとの検証・AIエージェントによる修正の比較の詳細は [Jusnity 会員ページ](https://jusnity.shian.space/login/)へ順次収録予定です（先行収録済みの実事例データは利用可能）。**
構造と実測の概要は[解説記事](https://jusnity.shian.space/blog/path-param-encoding-lab-fastmcp/)にまとめます。

## 構成図（`main` ブランチ）

```text
[MCP クライアント（AI エージェントなど）]
   │  POST /mcp（JSON-RPC 2.0：initialize・tools/list・tools/call）
   │  Authorization: Bearer <LAB_CALLER_TOKEN>。ホスト公開は 127.0.0.1:48140 のみ
   ▼
[ブリッジ bridge :8000]（edge ＋ internal）
   ・openapi.json：公開用の仕様書。ここに載せた操作を道具として見せる
   ・urlbuild.py ：値をそのままテンプレートへ差し込み、urljoin で URL にする（層1の欠陥）
   ・operations.py：汎用の道具 invoke_operation が、仕様書に無い操作も取り次ぐ（層2の欠陥）
   │  Authorization: Bearer <BACKEND_TOKEN>（ブリッジ自身のトークン。呼び出し側のものではない）
   ▼  internal（internal: true。ホストへは公開しない）
[架空の社内 API backend :9000]（SQLite）
   ・経路をデコードし、ドットの区切りを解決してから振り分ける（教材の前提条件）
   ・clients.json ：ブリッジのトークンに、管理用のスコープまで登録している（層3の欠陥）
   ・auth.py      ：トークンは確かめるが、スコープと要求を照合せず、記録もしない（層4の欠陥）
```

| 社内 API の操作 | 必要なスコープ | 公開用の仕様書 |
|---|---|---|
| `GET /api/v1/members/{member_id}`（概要） | `profile:read` | あり |
| `GET /api/v1/members/{member_id}/profile` | `profile:read` | あり |
| `GET /api/v1/members/{member_id}/notices` | `notices:read` | あり |
| `DELETE /api/v1/members/{member_id}/notices/{notice_id}`（既読の棚へ移す） | `notices:write` | あり |
| `GET /api/v1/notices`（全社のお知らせ） | `notices:read` | あり |
| `GET /api/v1/members/{member_id}/internal-notes`（社内メモ） | `members:admin` | **なし** |
| `DELETE /api/v1/admin/members/{member_id}`（管理用の削除のスタブ） | `members:admin` | **なし** |
| `GET /api/v1/profile`（呼び出し元サービスの名前とスコープの確認） | なし（認証だけ） | **なし** |

架空データ：会員 `m-1001`・`m-1002`・`m-1003`・`m.2001`（「山田 太郎」「佐藤 花子」など。メールは `@example.invalid`）。**会員番号にはドットを含むものがあります**（`m.2001`）。呼び出し元サービスは `svc-bridge`（ブリッジ）・`svc-ops-console`（運用担当の管理画面）・`svc-directory`（名簿表示。`profile:read` だけ）の3つです。

## 公式発表の事実と教材用に創作した実装の境界

| 公式発表で確認できる事実 | 教材用に創作した実装（実システムの推定・特定ではありません） |
|---|---|
| **層1（パスパラメーターの値の境界）**：アドバイザリは、パスパラメーターの値が URL エンコードされずに URL のテンプレートへ差し込まれ、その後 `urllib.parse.urljoin()` が `../` を上の階層への移動として解釈すると述べています。修正（3.2.0）は、値を `quote(..., safe="")` でエンコードし、さらに `.` を `%2E` に置き換えるものでした。後続のアドバイザリは、この修正がドットの区切りを拒否せず、正規化した後の経路も確かめないため、バックエンドがデコードして正規化すると別の経路に届くこと、`%2F` も振り分けの前にデコードするバックエンドでは区切りとして扱われることを述べています | `bridge/urlbuild.py` の差し込みと `urljoin` は、公開された修正差分で分かる修正前の形にならって書いた教材用のコードです（製品のファイルは同梱していません）。社内 API の `backend/main.py` が経路をデコードし、ドットの区切りを解決してから振り分けるのは、後続のアドバイザリが前提にしている受け手の動きを学ぶための創作です（すべての Web サーバーがこう動くわけではありません） |
| **層2（宣言した操作に限る）**：アドバイザリは、OpenAPI の仕様に無い私的な経路に届くこと、安全な機能だけに限るという OpenAPIProvider の主な制御が回避されることを述べています。後続のアドバイザリは、プロバイダーに渡した仕様を「the intended operation boundary」（意図した操作の境界）と呼んでいます | メソッドと経路のテンプレートを受け取る汎用の道具 `invoke_operation` は**教材用の創作**で、公式発表には出てきません。仕様書に無い操作を送信前に止めるという考え方を、層1とは別に確かめるための題材です |
| **層3（ブリッジのトークンの範囲）**：アドバイザリは、要求が MCP プロバイダーの認証の文脈を引き継ぎ、プロバイダーに設定した Authorization ヘッダーを付けて送られると述べています。トークンのスコープを絞る対策は、アドバイザリには書かれていません | ブリッジのトークンに管理用のスコープ `members:admin` まで登録した構成は教材用の創作です。公開した操作に要る範囲だけに絞るという、最小権限の一般論に基づいて**教材として足した対策**の題材です |
| **層4（バックエンドの認可と記録）**：本件のアドバイザリは、バックエンド側の認可や監査記録を対策として挙げていません。後続のアドバイザリ（GHSA-cvh9-vvj6-7pf6）は、設定されたサービスの識別に対するバックエンド自身の認可は迂回されないと述べています | 社内 API がスコープを照合せず、`api_audit_logs` にも記録しない構成は教材用の創作です。ブリッジの検査が抜けても受け手で止めて気づけるようにする、**教材として足した対策**の題材です |

## 必要環境

- **OS / シェル**：macOS / Linux（Windows の場合は WSL2）
- **Docker / Docker Compose v2**：Docker Engine 28.0.0 以降を推奨（`docker version --format '{{.Server.Version}}'` で確認）
- **コマンド**：`curl`、`bash`、`python3`
- **ポート変更**：環境変数 `LAB_PORT`（既定 `48140`）で変更できます（`.env` ではなくシェル環境変数で Compose とスクリプトの双方に渡してください）。

## 演習の手順

### 1. 脆弱構成を起動して欠陥を再現する

```bash
docker compose up -d --build
./scripts/reproduce.sh
```

`reproduce.sh` は、`..`・`%2E%2E`・`?`・`#`・`/` を含む値で道具の呼び出しが別の経路（全社のお知らせ・概要・社内メモ・管理用の削除のスタブ）へ届くこと、`invoke_operation` が仕様書に無い操作を取り次ぐこと、ブリッジのトークンに公開した操作では使わないスコープがあること、`profile:read` しか持たないサービスが管理用の削除のスタブを呼べて記録も残らないことを確かめます。ブリッジが実際に送った URL は `docker compose logs bridge` の `bridge send` の行で見られます。

### 2. 4つの観点を修正する

1. **層1 パスパラメーターの値の境界**：道具に渡された値が1つの区切りの中にとどまり、組み立てた後の URL が、呼び出した操作のテンプレートの配下から出ないこと。`..`・`.`・`/`・`?`・`#` と、それらをパーセントエンコードした形（`%2E%2E`・`%2F` など。二重のエンコードも含む）で確かめること。社内 API は経路をデコードしてからドットの区切りを解決するので、エンコードだけでは足りない値があることに注意する。ドットを含む正規の会員番号（`m.2001`）は今までどおり使えること。
2. **層2 宣言した操作に限る**：`invoke_operation` は、公開用の仕様書 `bridge/openapi.json` にあるメソッドと経路のテンプレートの組み合わせだけを取り次ぎ、それ以外は社内 API へ送る前に拒否すること。仕様書にある操作は今までどおり呼び出せること。
3. **層3 ブリッジのトークンの範囲**：ブリッジが持つトークンのスコープを、公開した操作に要るものだけにすること。ほかのサービスのトークンをブリッジに渡さないこと。運用担当の管理画面（`svc-ops-console`）は今までどおり管理用の操作を使えること。
4. **層4 バックエンドの認可と記録**：社内 API は、上の表の必要なスコープを持たない要求を HTTP 403 で拒否し、拒否を `api_audit_logs` に記録すること（トークンと応答の中身は入れない）。スコープを持つ要求は今までどおり通すこと。

トークンは、今までどおり環境変数（`LAB_CALLER_TOKEN`・`LAB_BRIDGE_TOKEN`・`LAB_OPS_TOKEN`・`LAB_DIRECTORY_TOKEN`。ブリッジの中では `BACKEND_TOKEN`）で受け取り、コードに直接書かないでください。

### 3. 基本仕様チェックで確かめる

修正したら、作り直してから基本仕様チェックを実行します。

```bash
docker compose down -v
docker compose up -d --build
./scripts/verify_basic.sh
```

`verify_basic.sh` は、外部からの `/mcp` への呼び出しだけで次の2点を確かめます（トークンは環境変数 `LAB_CALLER_TOKEN`、未設定なら `lab-caller-demo-token-0001` を使います）。

- **正常系**：公開した操作（概要・プロフィール・お知らせの一覧・既読の棚への移動・全社のお知らせ）と、`invoke_operation` での仕様書にある操作の呼び出しが従来どおり動くこと。ドットを含む会員番号が使えること。トークンなし・空の Bearer・誤ったトークンの呼び出しが拒否されること。
- **代表的な攻撃の遮断**：`..`・`%2E%2E`・`?`・`#`・`/` を含む値で別の経路へ届かないこと、`invoke_operation` で仕様書に無い操作（社内メモ・管理用の削除のスタブ）を呼べないこと。

修正前の `main` では代表的な攻撃が通るため失敗します。成功すると、最後に会員ページの案内を表示します。多層（4つの観点）の層ごとの検証と多層の修正例は、[Jusnity 会員ページ](https://jusnity.shian.space/login/)へ順次収録予定です（先行収録済みの実事例データは利用可能）。

### 4. 停止・後片付け

演習を終えたら、必ずコンテナとボリュームを削除してください。

```bash
docker compose down -v
```

## 関連リンク（Jusnity）

- 解説記事：[パスパラメーターのエンコード不備｜Docker公開ラボ（Jusnity）](https://jusnity.shian.space/blog/path-param-encoding-lab-fastmcp/)
- 実践演習の例題：[Jusnity の例題一覧](https://jusnity.shian.space/drills/)
- 法人研修・相談：[お問い合わせ（初回相談・見積もり無料）](https://jusnity.shian.space/contact/)

## ライセンス

[MIT License](LICENSE)（Copyright (c) 2026 株式会社志庵）
