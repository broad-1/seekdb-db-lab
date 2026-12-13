"""检索效果评测: 纯向量 / 纯关键词(BM25) / 朴素RRF / 门控混合 四组对比.

指标:
  Hit@1      Top1 是否命中正确答案来源
  Recall@K    TopK 是否包含正确答案来源
  MRR@K       正确来源首次出现名次的倒数均值
  越权条数     返回结果中违反权限边界的条数 (必须为 0)

用法 (WSL2, 先停掉 app.py):
    source ~/seekdb-labs/project2/.venv/bin/activate
    cd /mnt/d/课件报告/大三上/数据库/实验/大实验/project2
    python eval_retrieval.py

结果为同目录 eval_results.md, 可直接作为实验报告的检索效果对比表.
"""
import json
import os
import time

import db
import rag_index

BASE = os.path.dirname(os.path.abspath(__file__))
MODES = [
    ("vector", "纯向量"),
    ("bm25", "纯关键词 BM25"),
    ("rrf", "朴素 RRF 融合"),
    ("hybrid", "门控混合"),
]


def load_eval():
    with open(os.path.join(BASE, "eval_set.json"), encoding="utf-8") as f:
        return json.load(f)


def resolve(spec):
    """解析用户、课堂范围与 gold 来源 ID."""
    with db.conn() as c:
        cur = c.cursor()
        cur.execute(
            f"SELECT username, role FROM account "
            f"WHERE username='{rag_index._esc(spec['user'])}'"
        )
        user = cur.fetchone()
        if not user:
            raise SystemExit(f"评测用户不存在: {spec['user']}")

        cur.execute("""
            SELECT co.name, m.title, m.material_id
            FROM teacher_material m JOIN course co ON m.course_id = co.course_id
            WHERE m.status='active'
        """)
        gold = {}
        for cname, title, mid in cur.fetchall():
            key = f"{cname}|{title}"
            gold.setdefault(key, set()).add(("teacher_material", int(mid)))

        cur.execute(
            f"SELECT course_id FROM enrollment "
            f"WHERE student_id={int(user[0])} AND status='active'"
        )
        courses = {int(r[0]) for r in cur.fetchall()}
    return (int(user[0]), user[1], user[2]), gold, courses


def allowed(row, user, courses):
    if row[6] == "private":
        return int(row[4]) == int(user[0])
    return int(row[5]) in courses


def run_mode(mode, items, gold_map, user, courses, k):
    ranks, lat, misses = [], [], []
    violations = 0
    for it in items:
        t0 = time.perf_counter()
        rows = rag_index.retrieve(user, it["question"], top_k=k, mode=mode)
        lat.append((time.perf_counter() - t0) * 1000)

        want = set()
        for key in it["gold"]:
            want |= gold_map.get(key, set())

        rank = None
        for i, r in enumerate(rows, 1):
            if (r[0], int(r[1])) in want:
                rank = i
                break
        ranks.append(rank)
        for r in rows:
            if not allowed(r, user, courses):
                violations += 1
        if rank is None:
            misses.append({
                "id": it["id"],
                "question": it["question"],
                "got": [f"{r[0]}:{int(r[1])}" for r in rows],
            })

    n = len(items)
    hit1 = sum(1 for r in ranks if r == 1) / n
    recall = sum(1 for r in ranks if r and r <= k) / n
    mrr = sum(1.0 / r for r in ranks if r and r <= k) / n
    return {
        "mode": mode,
        "hit1": hit1,
        "recall": recall,
        "mrr": mrr,
        "latency": sum(lat) / n,
        "violations": violations,
        "ranks": ranks,
        "misses": misses,
    }


def main():
    spec = load_eval()
    user, gold_map, courses = resolve(spec)
    items, k = spec["items"], int(spec.get("k", 5))

    missing = sorted({key for it in items for key in it["gold"] if key not in gold_map})
    if missing:
        print("[WARN] 以下 gold 锚点找不到对应资料，请检查 eval_set.json:")
        for key in missing:
            print("  -", key)

    results = {}
    rag_index.embed(["预热"])       # 先加载模型, 避免把冷启动算进向量检索耗时
    print("[eval] 预热各检索通道 ...")
    for mode, _label in MODES:
        run_mode(mode, items, gold_map, user, courses, k)
    for mode, _label in MODES:
        print(f"[eval] {mode} ...")
        results[mode] = run_mode(mode, items, gold_map, user, courses, k)

    lines = []
    lines.append("# 检索效果评测结果\n")
    lines.append(f"- 数据集：`eval_set.json`（{len(items)} 条标注问题，含 10 条改写问法）")
    lines.append(f"- 评测用户：`{user[1]}`（可访问 {len(courses)} 门已选课程）")
    lines.append(f"- K = {k}，语料为 20 份课程资料 + 10 条学生笔记")
    lines.append(f"- 生成时间：{time.strftime('%Y-%m-%d %H:%M:%S')}\n")

    lines.append("## 总体指标\n")
    lines.append("| 检索方式 | Hit@1 | Recall@5 | MRR@5 | 平均耗时(ms) | 越权条数 |")
    lines.append("|---|---|---|---|---|---|")
    for mode, label in MODES:
        r = results[mode]
        lines.append(
            f"| {label} | {r['hit1']:.3f} | {r['recall']:.3f} | {r['mrr']:.3f} "
            f"| {r['latency']:.1f} | {r['violations']} |"
        )

    lines.append("\n## 分题型指标\n")
    lines.append("| 检索方式 | 术语题 Hit@1 | 术语题 Recall@5 | 改写题 Hit@1 | 改写题 Recall@5 |")
    lines.append("|---|---|---|---|---|")
    term_idx = [i for i, it in enumerate(items) if it["id"] <= 30]
    para_idx = [i for i, it in enumerate(items) if it["id"] > 30]

    def sub(mode, idxs):
        rs = [results[mode]["ranks"][i] for i in idxs]
        n = max(len(rs), 1)
        return (sum(1 for r in rs if r == 1) / n,
                sum(1 for r in rs if r and r <= k) / n)

    for mode, label in MODES:
        t1, tr = sub(mode, term_idx)
        p1, pr = sub(mode, para_idx)
        lines.append(f"| {label} | {t1:.3f} | {tr:.3f} | {p1:.3f} | {pr:.3f} |")

    def compare(base, target):
        better = worse = same_n = 0
        for rb, rt in zip(results[base]["ranks"], results[target]["ranks"]):
            if rt is not None and (rb is None or rt < rb):
                better += 1
            elif rb is not None and (rt is None or rt > rb):
                worse += 1
            else:
                same_n += 1
        return better, worse, same_n

    bv, wv, sv = compare("vector", "hybrid")
    bb, wb, sb = compare("bm25", "hybrid")
    lines.append(
        f"\n门控混合相对纯向量：**提升 {bv} 题，下降 {wv} 题，持平 {sv} 题**；"
        f"相对 BM25：**提升 {bb} 题，下降 {wb} 题，持平 {sb} 题**。\n"
    )

    lines.append("## 逐题名次\n")
    lines.append("| # | 问题 | 期望来源 | 纯向量 | BM25 | RRF | 门控混合 |")
    lines.append("|---|---|---|---|---|---|---|")
    for i, it in enumerate(items):
        def fmt(mode):
            r = results[mode]["ranks"][i]
            return "-" if r is None else str(r)
        lines.append(
            f"| {it['id']} | {it['question']} | {' / '.join(it['gold'])} "
            f"| {fmt('vector')} | {fmt('bm25')} | {fmt('rrf')} | {fmt('hybrid')} |"
        )

    lines.append("\n## 未命中明细\n")
    for mode, label in MODES:
        misses = results[mode]["misses"]
        lines.append(f"### {label}（{len(misses)} 题未命中）")
        if not misses:
            lines.append("全部命中。\n")
            continue
        for m in misses:
            lines.append(f"- #{m['id']} {m['question']} → 实际召回 {', '.join(m['got']) or '空'}")
        lines.append("")

    text = "\n".join(lines)
    out = os.path.join(BASE, "eval_results.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write(text)

    print(text)
    print(f"[eval] 已写入 {out}")

    db.close()


if __name__ == "__main__":
    main()
