# Face Auth Zero-Trust (GitHub Starter Kit)

生体画像（顔写真・動画フレーム）をディスクやリポジトリに永続化せず、
**英数字ID（例: `FAC-XXXXXXXX`）× 特徴ベクトル（Embedding）** を中心に管理する顔認証システムのスターターキットです。

## 構成
- `.github/workflows/ci-security.yml`: シークレット検知、SQLiteスキーマ検証、JS構文チェック、pytest
- `docs/`: GitHub Pages 向けフロントエンド（リアルタイム顔枠描画・ミラー補正・2FAフォールバック）
- `migrations/001_init_schema.sql`: データベーススキーマ
- `backend/`: FastAPI/Python ベースの暗号化・照合・PAM/IAM・監査/同期モジュール
- `tests/`: ユニットテスト

## 注意事項
- 本番運用では、GitHub Pages 単体に秘密鍵・KMS鍵・DB認証情報を置かないでください。
- 特権昇格や本番サーバー操作は顔認証単独を許可せず、MFA/WebAuthn/JITと併用してください。
