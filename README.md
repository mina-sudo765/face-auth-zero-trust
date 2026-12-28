# Face Auth Zero-Trust (GitHub Starter Kit)

生体画像（顔写真・動画フレーム）をディスクやリポジトリに永続化せず、
**英数字ID（例: `FAC-XXXXXXXX`）× 特徴ベクトル（Embedding）** を中心に管理する顔認証システムのスターターキットです。

## 構成
- `.github/workflows/ci-security.yml`: シークレット検知、SQLiteスキーマ検証、JS構文チェック、pytest
- `docs/`: GitHub Pages 向けフロントエンド（リアルタイム顔枠描画・ミラー補正・2FAフォールバック）
- `migrations/001_init_schema.sql`: データベーススキーマ
- `backend/`: FastAPI ベースの API サーバーひな形と暗号化・照合モジュール
  - `app.py`: `GET /health`, `POST /v1/face/enroll`, `POST /v1/face/verify`
  - `db.py`: SQLite 初期化およびハッシュチェーン付き監査ログ（`auth_logs`）
  - `embedder.py`: 特徴ベクトル抽出インターフェースと開発用 `StubEmbedder`
  - `config.py`: しきい値・モデル／鍵バージョン設定
  - `kms_envelope.py`: AES-256-GCM エンベロープ暗号化（AAD 検証付き）
  - `matcher.py`: コサイン類似度・判定ロジック
- `tests/`: 暗号化・照合・API サーバーのユニット／統合テスト
- `requirements.txt` / `requirements-dev.txt`: Python 依存パッケージ定義
- `.env.example`: 環境変数サンプル（実キーは含めません）

## ローカル起動方法（API サーバー）

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 32バイトの KEK をローカルで生成（Git にコミットしないこと）
export FACE_AUTH_KEK_B64="$(python3 -c 'import base64, os; print(base64.b64encode(os.urandom(32)).decode())')"
export FACE_AUTH_ENV=development
export FACE_AUTH_DB_PATH=face_auth.sqlite3
export FACE_AUTH_CORS_ORIGINS="https://mina-sudo765.github.io,http://localhost:8000,http://127.0.0.1:8000"

uvicorn backend.app:app --reload --host 127.0.0.1 --port 8000
```

動作確認:

```bash
curl http://127.0.0.1:8000/health
```

- `FACE_AUTH_ENV=development`（既定）で `FACE_AUTH_KEK_B64` を省略すると、メモリ内の一時鍵で起動します（再起動後に既存テンプレートは復号できません）。
- `FACE_AUTH_ENV=production` では `FACE_AUTH_KEK_B64` が必須で、未設定・不正値の場合は起動を拒否します（Fail-Closed）。

## テスト実行

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

## フロントエンドからの接続先 URL 設定方法

`docs/face-client.js` は以下の優先順位で API ベース URL を解決します（許可されるのは `https://` または `http://localhost` / `http://127.0.0.1` のみ）。

1. `window.FACE_AUTH_API_BASE`（HTML 読み込み時にスクリプトで指定）
2. `<meta name="face-auth-api-base" content="https://your-api.example.com" />`（`docs/index.html` に追記）
3. URL クエリ `?api_base=https://your-api.example.com`
   - 例: `https://mina-sudo765.github.io/face-auth-zero-trust/?api_base=http://127.0.0.1:8000`
4. `localStorage.setItem("face_auth_api_base", "https://your-api.example.com")`
5. 未指定時の既定値: `https://auth-api.example.internal`

API サーバー側では、フロントエンドのオリジンを `FACE_AUTH_CORS_ORIGINS` にカンマ区切りで指定してください（`credentials: "include"` のため `*` は無効化しています）。

## 注意事項
- `backend/embedder.py` の `StubEmbedder` は API フロー確認用の決定論的スタブであり、**実運用・生体認証には使用できません**。本番では承認済みの推論モデル（例: ArcFace / ONNX Runtime）へ差し替えてください。
- 本番運用では、GitHub Pages 単体に秘密鍵・KMS 鍵・DB 認証情報を置かないでください。
- 特権昇格や本番サーバー操作は顔認証単独を許可せず、MFA/WebAuthn/JIT と併用してください。
