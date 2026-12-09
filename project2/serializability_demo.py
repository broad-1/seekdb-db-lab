"""优先图判环：演示冲突可串行化。

把 A 想成“课程 12 的已选人数”，B 想成“选课记录”。
不连数据库，只分析写死的调度。
"""
from collections import defaultdict


def fmt(op, txn, item):
    """把 T1 + R + A 显示成 R1(A)。"""
    return f"{op}{txn[1:] if txn.startswith('T') else txn}({item})"


def find_conflicts(schedule):
    """同一数据项、不同事务、至少一个写操作 -> 冲突，加一条优先边。"""
    edges, details = set(), []
    for i, (t1, op1, item1) in enumerate(schedule):
        for t2, op2, item2 in schedule[i + 1:]:
            if t1 != t2 and item1 == item2 and ("W" in (op1, op2)):
                edges.add((t1, t2))
                details.append(
                    f"{fmt(op1, t1, item1)} 先于 {fmt(op2, t2, item2)}  =>  {t1} -> {t2}"
                )
    return edges, details


def has_cycle(nodes, edges):
    """DFS 三色标记：0 未访问，1 正在访问，2 已完成。"""
    graph = defaultdict(list)
    for a, b in edges:
        graph[a].append(b)
    state = {}

    def dfs(u):
        state[u] = 1
        for v in graph[u]:
            if state.get(v, 0) == 1:
                return True
            if state.get(v, 0) == 0 and dfs(v):
                return True
        state[u] = 2
        return False

    return any(state.get(n, 0) == 0 and dfs(n) for n in nodes)


def topo_order(nodes, edges):
    """无环时给出一个等价的串行顺序。"""
    graph = defaultdict(list)
    indeg = {n: 0 for n in nodes}
    for a, b in edges:
        graph[a].append(b)
        indeg[b] += 1
    queue = [n for n in nodes if indeg[n] == 0]
    order = []
    while queue:
        u = queue.pop(0)
        order.append(u)
        for v in graph[u]:
            indeg[v] -= 1
            if indeg[v] == 0:
                queue.append(v)
    return order


def analyze(name, schedule):
    nodes = sorted({t for t, _, _ in schedule})
    edges, details = find_conflicts(schedule)
    print(f"\n=== {name} ===")
    print("调度:", " ".join(fmt(op, t, item) for t, op, item in schedule))
    print("冲突:")
    for line in details:
        print("  " + line)
    print("优先图:", ", ".join(f"{a}->{b}" for a, b in sorted(edges)) or "无")
    if has_cycle(nodes, edges):
        print("判定: 有环 -> 不可冲突可串行化")
    else:
        print(f"判定: 无环 -> 冲突可串行化，等价串行顺序 {', '.join(topo_order(nodes, edges))}")


if __name__ == "__main__":
    # 可串行化：T1 先完成 A、B，T2 再接着做；优先图只有 T1 -> T2
    analyze("可串行化调度", [
        ("T1", "R", "A"), ("T1", "W", "A"),
        ("T2", "R", "A"), ("T2", "W", "A"),
        ("T1", "R", "B"), ("T1", "W", "B"),
        ("T2", "R", "B"), ("T2", "W", "B"),
    ])

    # 不可串行化：两个事务先都读 A，再都写 A，形成 T1 <-> T2 环
    analyze("不可串行化调度", [
        ("T1", "R", "A"), ("T2", "R", "A"),
        ("T1", "W", "A"), ("T2", "W", "A"),
    ])
