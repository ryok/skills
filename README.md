# My Skills

Claude Code 用のカスタムスキル集です。

## スキル一覧

| スキル | 説明 |
|--------|------|
| [serato-library-fixer](skills/serato-library-fixer/) | Serato DJ Pro のライブラリパスが壊れた時にパスを修正する |

## インストール

スキルフォルダを自分のプロジェクトの `.claude/skills/` にコピーしてください。

```bash
# リポジトリをクローン
git clone https://github.com/<user>/myskills.git

# 特定のスキルを自分のプロジェクトにコピー
cp -r myskills/skills/serato-library-fixer /path/to/project/.claude/skills/
```

## スキルの作り方

`template/SKILL.md` をベースに新しいスキルを作成できます。

```bash
cp -r template skills/my-new-skill
# skills/my-new-skill/SKILL.md を編集
```

SKILL.md には以下の frontmatter が必要です:

```yaml
---
name: my-skill-name
description: スキルの説明（いつトリガーすべきかも含む）
---
```

## ライセンス

MIT
