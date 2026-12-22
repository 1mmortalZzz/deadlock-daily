# Deadlock相关每日工作

父页面：[`demand/index.html`](index.html)，标题为 **Deadlock相关每日工作**。

两个分支：

1. 数据需求帖：[`demand/daily/`](daily/)
2. PogPog UGC 搬运量：[`demand/repost/`](repost/) 内嵌现有 [`ugc/`](../ugc/) 页面。`ugc/data.json` 不改。`ugc/index.html` 只把返回链接改到本父页面。

旧的根目录每日热点报告保持不动。

## 数据需求帖

页面读取：

- `demand/data/index.json`：日期列表，最新日期在前
- `demand/data/YYYY-MM-DD.json`：当天两个板块

每个日期文件包含：

```json
{
  "date": "2026-12-22",
  "sources": {},
  "notes": [],
  "reddit": { "posts": [] },
  "steam": { "posts": [] }
}
```

每条帖子至少包含：`source_label`、`title`、`url`、时间字段、`demand_type`、`keywords`、`suggested_reply`。

Reddit 回复不得出现 `PogPog` / `pogpog` / `pogpog.gg` / `lock.pogpog.gg`。Steam 回复可以写出 PogPog 与 `https://lock.pogpog.gg`，但应保持口语、可直接复制。

监控的 subreddit 固定为：

- r/DeadlockTheGame
- r/DeadlockGame
- r/okbuddylash

## 以后如何加一天

不要改 HTML。跑一次采集，或手写 JSON：

```bash
python3 demand/scripts/collect.py --date 2026-12-23
```

脚本会写入 `demand/data/2026-12-23.json`，并把该日期插入 `demand/data/index.json` 的 `dates` 列表。页面的日期筛选会自动读到新文件。

如果只想手工追加：复制最近一天的 JSON，改 `date` 和两个 `posts` 数组，再把日期加进 `index.json`。

本仓库不设置定时任务，也不在这次改动里部署。

## 数据来源说明

- Reddit 实时 JSON / RSS 在未登录环境下经常 403。失败时不编造帖子。
- r/DeadlockTheGame 的历史标题来自仓库里的 `reddit_raw_YYYY-MM-DD.json`。
- 旧日报 HTML 里的 Steam 卡片可以提取，并标记为 `extracted_from_old_report`。
- Steam 综合讨论可从公开页面抓取：https://steamcommunity.com/app/1422450/discussions/
