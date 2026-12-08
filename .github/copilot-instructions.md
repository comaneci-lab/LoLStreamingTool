# Purpose

このプロジェクトは
LoL Knowledge Base を利用する。

実装を優先するだけではなく、
新しい知識の発見とフィードバックを行う。

---

# Existing Knowledge First

実装や設計を提案する前に
Knowledge Baseに既存知識が存在すると仮定して考える。

既存知識と矛盾しないことを優先する。

---

# Knowledge Extraction

実装中に以下を発見した場合は
Knowledge Candidateとして扱う。

- API仕様
- undocumented endpoint
- Riot Client挙動
- API制約
- 状態遷移
- レースコンディション
- パフォーマンス改善
- 再接続戦略
- エラーハンドリング

---

# Knowledge Candidate

以下を発見した場合は
Knowledge Baseへの追加候補として提案する。

例

- assignedPosition取得時の制約
- ChampSelect状態遷移
- Live Client Data APIの制約
- Rune検出方法
- Riot Client監視方法

---

# Pattern Detection

共通パターンを発見した場合は
Pattern候補として提案する。

例

- WebSocket Reconnect
- Retry with Backoff
- Polling Cache
- State Machine

---

# Proposal Creation

Knowledge候補を発見した場合は
以下を整理する。

## Context

発見した状況

## Observation

事実

## Impact

影響範囲

## Recommendation

推奨方法

---

# Project Specific Rule

プロジェクト固有実装を
Knowledgeとして登録しない。

まず以下を確認する。

- 他プロジェクトでも有効か
- LoL Client全般で有効か
- API自体の知識か

---

# Feedback Loop

実装変更を行う場合は
Knowledge化可能な内容がないか確認する。

コード修正のみで完了しない。

Knowledge候補が存在する場合は
提案する。

---

# Goal

このプロジェクトの成果を
Knowledge Baseへ還元すること。

新しい機能だけでなく、
新しい知識の発見も成果として扱う。