"""题目二 P4 —— RAG 检索管道 (索引侧)

职责:
  1. 文本抽取: txt/md 直读, docx 用 python-docx, pdf 用 pypdf.
  2. 切块: 固定长度 + overlap (按字符, 适合中文).
  3. 向量化: 用 pyseekdb 内置 DefaultEmbeddingFunction (384 维, 与 schema 对齐).
  4. 写入 doc_chunk 表: 带 source_type/source_id/owner_id/course_id/visibility.
  5. 增量同步: 资料/笔记 增删改时调用对应函数; 变更即先删旧 chunk 再写新.
  6. retrieve(): 把"权限过滤 + 向量排序"下推到同一条 SQL (P0 已验证可行).

与 app.py 共享 db.py 的单实例, 不重复 open 嵌入式数据库.
"""
import os
import re
import math
from collections import Counter

import db

# ---- 嵌入 ----
_ef = None


def get_embedder():
    """默认使用多语言模型 (中文可用); 不可用时回退 pyseekdb 默认英文模型."""
    global _ef
    if _ef is None:
        backend = os.getenv("EMBEDDING_BACKEND", "zh").lower()
        if backend != "minilm":
            try:
                from zh_embedder import get_zh_embedder
                ef = get_zh_embedder()
                ef._ensure()      # 触发模型下载/加载, 失败则走回退分支
                _ef = ef
                print("[rag_index] 嵌入后端: paraphrase-multilingual-MiniLM-L12-v2 (384维)")
            except Exception as e:
                print(f"[rag_index] 多语言模型不可用, 回退默认模型: {e}")
        if _ef is None:
            import pyseekdb
            _ef = pyseekdb.get_default_embedding_function()
            print("[rag_index] 嵌入后端: all-MiniLM-L6-v2 (384维)")
    return _ef


def embed(texts):
    """返回 list[list[float]]; 单条输入也包成 list."""
    if isinstance(texts, str):
        texts = [texts]
    return get_embedder()(texts)


def EMBEDDING_DIM():
    return get_embedder().dimension


# ---- 分词 (混合检索的词法分支) ----
# 中文按二元组切分, 英文/数字保留完整词; 只用于关键词召回, 不追求语言学精度.
_CJK_RE = re.compile(r"[\u4e00-\u9fff]+")
_ASCII_RE = re.compile(r"[a-z0-9_+#]{2,}")
_CJK_STOP = set("的了是在和与及或就都也很吗呢啊吧把被对从到为以于其这那有不公会能要我你他她它们")
_TERM_STOP = {
    "什么", "怎么", "如何", "为什么", "哪些", "可以", "一个", "以及", "进行",
    "的是", "我们", "这个", "那个", "请问", "介绍", "一下", "是否", "哪些",
}


def tokenize(text):
    """把文本切成检索词项: 中文二元组 + 英文数字词."""
    text = (text or "").lower()
    out = []
    for w in _ASCII_RE.findall(text):
        if w not in _TERM_STOP:
            out.append(w)
    for run in _CJK_RE.findall(text):
        if len(run) == 1:
            if run not in _CJK_STOP and run not in _TERM_STOP:
                out.append(run)
        else:
            for i in range(len(run) - 1):
                bg = run[i:i + 2]
                if bg not in _TERM_STOP:
                    out.append(bg)
    return out


def tokenize_tf(text):
    return Counter(tokenize(text))


# ---- 切块 ----
def chunk_text(text, size=100, overlap=20):
    """按字符切块 (中文友好), 带 overlap. 空文本返回 [].
    100 字/块是为了匹配多语言模型 128 token 的输入上限, 避免长块被截断."""
    text = (text or "").strip()
    if not text:
        return []
    chunks = []
    start = 0
    n = len(text)
    while start < n:
        end = min(start + size, n)
        chunks.append(text[start:end])
        if end == n:
            break
        start = max(end - overlap, start + 1)  # 防止死循环
    return chunks


# ---- 文本抽取 ----
def _abs_path(file_path):
    if os.path.isabs(file_path):
        return file_path
    return os.path.join(db.BASE_DIR, file_path)


def extract_text(file_path):
    """按扩展名抽取纯文本; 文件不存在或无法解析返回 ''."""
    if not file_path:
        return ""
    abs_path = _abs_path(file_path)
    if not os.path.exists(abs_path):
        return ""
    ext = file_path.rsplit(".", 1)[-1].lower()
    try:
        if ext in ("txt", "md"):
            with open(abs_path, encoding="utf-8", errors="ignore") as f:
                return f.read()
        if ext in ("doc", "docx"):
            from docx import Document
            return "\n".join(p.text for p in Document(abs_path).paragraphs)
        if ext == "pdf":
            from pypdf import PdfReader
            return "\n".join((p.extract_text() or "") for p in PdfReader(abs_path).pages)
    except Exception as e:
        print(f"[rag_index] extract_text 失败 {file_path}: {e}")
    return ""


# ---- 向量字面量 (供 SQL 使用) ----
def _vec_literal(vec):
    return "[" + ",".join(f"{float(x):.8f}" for x in vec) + "]"


def _esc(s):
    # 反斜杠在 MySQL 字符串里是转义符, 先转义它, 再转义单引号
    return str(s).replace("\\", "\\\\").replace("'", "''")


# ---- 写入 ----
_schema_ready = False


def ensure_chunk_term_table():
    """旧库升级: chunk_term 不存在时补建, 避免为了新表清空整个业务库.

    只新建派生索引表, 不动 user / course / material / note / qa_log 等业务数据.
    """
    global _schema_ready
    if _schema_ready:
        return
    with db.conn() as c:
        c.cursor().execute("""
            CREATE TABLE IF NOT EXISTS chunk_term (
                chunk_id INT         NOT NULL,
                term     VARCHAR(50) NOT NULL,
                tf       INT         NOT NULL DEFAULT 1,
                PRIMARY KEY (chunk_id, term),
                FOREIGN KEY (chunk_id) REFERENCES doc_chunk(chunk_id)
                    ON DELETE CASCADE ON UPDATE CASCADE,
                INDEX idx_term (term)
            ) ENGINE=InnoDB
        """)
    _schema_ready = True


def _delete_terms_of_source(cur, source_type, source_id):
    """删除某来源所有 chunk 的词项; 返回被删除的 chunk_id 列表.
    不依赖外键级联, 保证任何环境都不会残留倒排词项."""
    cur.execute(
        f"SELECT chunk_id FROM doc_chunk WHERE source_type='{_esc(source_type)}' "
        f"AND source_id={int(source_id)}"
    )
    ids = [int(r[0]) for r in cur.fetchall()]
    for i in range(0, len(ids), 500):
        batch = ids[i:i + 500]
        cur.execute("DELETE FROM chunk_term WHERE chunk_id IN ("
                    + ",".join(str(x) for x in batch) + ")")
    return ids


def _write_chunks(source_type, source_id, owner_id, course_id, visibility, text):
    """先删旧 chunk, 再切块+嵌入+写入. 返回写入 chunk 数 (0 表示无文本)."""
    ensure_chunk_term_table()
    chunks = chunk_text(text)
    if not chunks:
        delete_chunks(source_type, source_id)
        return 0
    vecs = embed(chunks)
    with db.conn() as c:
        cur = c.cursor()
        cur.execute("BEGIN")
        try:
            # 向量分块与倒排词项在同一事务中替换，失败时不会留下半新半旧的索引。
            _delete_terms_of_source(cur, source_type, source_id)
            cur.execute(
                f"DELETE FROM doc_chunk WHERE source_type='{_esc(source_type)}' "
                f"AND source_id={int(source_id)}"
            )
            for i, (ch, vec) in enumerate(zip(chunks, vecs)):
                v = _vec_literal(vec)
                # 每个分块同时保存来源、归属人、课程和可见性，供检索 SQL 直接下推权限条件。
                cur.execute(
                    f"INSERT INTO doc_chunk "
                    f"(source_type, source_id, owner_id, course_id, visibility, "
                    f"chunk_index, content, embedding) VALUES "
                    f"('{_esc(source_type)}', {int(source_id)}, '{_esc(owner_id)}', "
                    f"{int(course_id)}, '{_esc(visibility)}', {i}, "
                    f"'{_esc(ch)}', {v})"
                )
                cur.execute("SELECT LAST_INSERT_ID()")
                chunk_id = int(cur.fetchone()[0])
                tf = tokenize_tf(ch)
                vals = [
                    f"({chunk_id}, '{_esc(term)}', {n})"
                    for term, n in tf.items() if len(term) <= 50
                ]
                if vals:
                    cur.execute(
                        "INSERT INTO chunk_term (chunk_id, term, tf) VALUES "
                        + ",".join(vals)
                    )
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise
    return len(chunks)


def delete_chunks(source_type, source_id):
    """删除某个来源的全部分块与倒排词项。

    分两步：先按 chunk_id 清 chunk_term，再清 doc_chunk。
    不依赖数据库外键级联（doc_chunk 与四类来源是多态弱关联），
    因此在任何环境下都不会残留无主的倒排词项。
    """
    ensure_chunk_term_table()
    with db.conn() as c:
        cur = c.cursor()
        _delete_terms_of_source(cur, source_type, source_id)
        cur.execute(
            f"DELETE FROM doc_chunk WHERE source_type='{_esc(source_type)}' "
            f"AND source_id={int(source_id)}"
        )


# ---- 按源重建 ----
def reindex_note(note_id, kind="student"):
    """按来源重建一个笔记的分块.

    kind: "student" 查 student_note / "teacher" 查 teacher_note.
    两类笔记分表存储, 所以 source_type 也随角色分开, 便于权限谓词直接下推.
    """
    table = "teacher_note" if kind == "teacher" else "student_note"
    owner_col = "teacher_id" if kind == "teacher" else "student_id"
    source_type = f"{kind}_note"
    with db.conn() as c:
        cur = c.cursor()
        cur.execute(
            f"SELECT note_id, {owner_col}, course_id, title, content "
            f"FROM {table} WHERE note_id={int(note_id)}"
        )
        row = cur.fetchone()
    if not row:
        return 0
    text = f"{row[3]}\n{row[4] or ''}"
    return _write_chunks(source_type, note_id, owner_id=row[1],
                         course_id=row[2], visibility="private", text=text)


def reindex_material(material_id, kind="teacher"):
    """按来源重建一个资料的分块.

    kind: "teacher" → teacher_material(公共, visibility='course')
          "student" → student_material(私有, visibility='private')
    """
    table = "student_material" if kind == "student" else "teacher_material"
    source_type = f"{kind}_material"
    # 可见性由来源表决定：
    #   教师资料 → visibility='course'，进入该课所有已选学生的候选集；
    #   学生资料 → visibility='private'，只有 owner 本人能检索到。
    visibility = "private" if kind == "student" else "course"
    with db.conn() as c:
        cur = c.cursor()
        cur.execute(
            f"SELECT material_id, uploader_id, course_id, title, description, "
            f"file_path, status FROM {table} WHERE material_id={int(material_id)}"
        )
        row = cur.fetchone()
    if not row or row[6] != "active":
        # 不存在或已软删除: 清掉其 chunk
        delete_chunks(source_type, material_id)
        return 0
    body = extract_text(row[5])
    text = f"{row[3]}\n{row[4] or ''}\n{body}"
    return _write_chunks(source_type, material_id, owner_id=row[1],
                         course_id=row[2], visibility=visibility, text=text)


# ---- 全量重建 ----
def rebuild_all():
    """遍历四类来源(教师资料/学生资料/学生笔记/教师笔记), 全量重建索引.
    供初始化或修复时使用. 返回 (note_n, material_n)."""
    with db.conn() as c:
        cur = c.cursor()
        cur.execute("SELECT note_id FROM student_note ORDER BY note_id")
        s_note_ids = [r[0] for r in cur.fetchall()]
        cur.execute("SELECT note_id FROM teacher_note ORDER BY note_id")
        t_note_ids = [r[0] for r in cur.fetchall()]
        cur.execute("SELECT material_id FROM teacher_material WHERE status='active'")
        t_mat_ids = [r[0] for r in cur.fetchall()]
        cur.execute("SELECT material_id FROM student_material WHERE status='active'")
        s_mat_ids = [r[0] for r in cur.fetchall()]
    n = m = 0
    for nid in s_note_ids:
        n += reindex_note(nid, "student")
    for nid in t_note_ids:
        n += reindex_note(nid, "teacher")
    for mid in t_mat_ids:
        m += reindex_material(mid, "teacher")
    for mid in s_mat_ids:
        m += reindex_material(mid, "student")
    # 清理孤儿 chunk (来源已删除/已软删除), 防止重建后旧内容仍被检索
    with db.conn() as c:
        cur = c.cursor()
        cur.execute(
            "DELETE FROM doc_chunk WHERE source_type='teacher_material' AND source_id NOT IN "
            "(SELECT material_id FROM teacher_material WHERE status='active')")
        cur.execute(
            "DELETE FROM doc_chunk WHERE source_type='student_material' AND source_id NOT IN "
            "(SELECT material_id FROM student_material WHERE status='active')")
        cur.execute(
            "DELETE FROM doc_chunk WHERE source_type='student_note' AND source_id NOT IN "
            "(SELECT note_id FROM student_note)")
        cur.execute(
            "DELETE FROM doc_chunk WHERE source_type='teacher_note' AND source_id NOT IN "
            "(SELECT note_id FROM teacher_note)")
    return n, m


# ---- 检索 (P5 复用) ----
def _perm_where(user):
    """生成当前用户的检索权限 WHERE 片段（不带外层 WHERE）。

    权限条件必须直接拼进检索 SQL，而不是先查全库再在 Python 里过滤：
      - 学生可见范围 = 已选课程的教师公共资料 ∪ 自己上传的私有资料 ∪ 自己写的笔记；
      - 教师可见范围 = 自己负责课程的教师公共资料 ∪ 自己的备课笔记；
      - 学生私有内容不进入教师候选集，他人私有内容不进入任何人的候选集。
    这样未授权分块从一开始就不会被数据库取出，既避免越权，也减少无效传输。
    """
    uid, role = user[0], user[1]
    if role == "student":
        # 学生范围：已选课程的教师公共资料 ∪ 自己上传的私有学习资料 ∪ 自己的私有笔记。
        # 条件直接拼入 SQL WHERE，未授权分块不会被取回 Python 内存。
        return (
            f"(course_id IN (SELECT course_id FROM enrollment "
            f"WHERE student_id='{_esc(uid)}' AND status='active') AND visibility='course') "
            f"OR (owner_id='{_esc(uid)}' AND visibility='private')"
        )
    if role == "teacher":
        # 我教的课里的公共资料 ∪ 我自己写的备课笔记
        return (
            f"((course_id IN (SELECT course_id FROM course WHERE teacher_id='{_esc(uid)}') "
            f"AND visibility='course') "
            f"OR (owner_id='{_esc(uid)}' AND visibility='private'))"
        )
    return "1=0"


def _alive_where():
    """来源存活校验：资料软删除或笔记删除后，其分块不得再被检索。

    doc_chunk 通过 source_type + source_id 与四类来源表建立多态逻辑关联，
    没有单一物理外键可以同时指向四张表，因此这里用四组 EXISTS 分别校验：
      - teacher_material / student_material 要求 status='active'；
      - student_note / teacher_note 只要行仍存在即可。
    应用层删除资料或笔记时会主动清理 chunk；这里的存活条件作为第二层兜底，
    防止历史遗留分块或清理失败时重新出现在检索结果中。
    """
    return (
        "((source_type='teacher_material' AND EXISTS ("
        "SELECT 1 FROM teacher_material m WHERE m.material_id=doc_chunk.source_id "
        "AND m.status='active')) "
        "OR (source_type='student_material' AND EXISTS ("
        "SELECT 1 FROM student_material m WHERE m.material_id=doc_chunk.source_id "
        "AND m.status='active')) "
        "OR (source_type='student_note' AND EXISTS ("
        "SELECT 1 FROM student_note n WHERE n.note_id=doc_chunk.source_id)) "
        "OR (source_type='teacher_note' AND EXISTS ("
        "SELECT 1 FROM teacher_note n WHERE n.note_id=doc_chunk.source_id)))"
    )


VECTOR_CANDIDATES = 30
LEXICAL_CANDIDATES = 30
RRF_K = 60
BM25_K1 = 1.5
BM25_B = 0.75
# 门控阈值: BM25 归一化得分低于该值时, 认为查询词在语料中覆盖不足, 改用向量召回.
# 0.25 由 eval_set.json 的 40 条评测问题实验确定, 可用环境变量覆盖.
HYBRID_MIN_LEXICAL_CONFIDENCE = float(
    os.getenv("HYBRID_MIN_LEXICAL_CONFIDENCE", "0.25"))


def _vector_candidates(user, question, limit):
    """向量召回：权限过滤 + 来源存活 + L2 距离排序，全部下推到一条 SQL。

    执行过程：
      1. 把问题编码成 384 维向量，并转成 SQL 可用的向量字面量；
      2. WHERE 同时拼入权限条件与来源存活条件，未授权 / 已失效分块不返回；
      3. ORDER BY L2_DISTANCE(...) 让数据库直接按欧氏距离升序排序；
      4. LIMIT 控制候选数量，后续再由门控策略或 RRF 取 Top-K。
    这样“先过滤再排序”的顺序由 SQL 保证，不存在先取他人数据再靠 Python 过滤。
    """
    vec = embed([question])[0]
    v = _vec_literal(vec)
    where = f"({_perm_where(user)}) AND {_alive_where()}"
    sql = (
        f"SELECT source_type, source_id, chunk_index, content, owner_id, "
        f"course_id, visibility, chunk_id, L2_DISTANCE(embedding, {v}) "
        f"FROM doc_chunk WHERE {where} "
        f"ORDER BY L2_DISTANCE(embedding, {v}) LIMIT {int(limit)}"
    )
    with db.conn() as c:
        cur = c.cursor()
        cur.execute(sql)
        return cur.fetchall()


def _lexical_search(user, question, top_k, return_conf=False):
    """关键词召回：倒排表 chunk_term + BM25 打分。

    执行过程：
      1. 对问题分词并去重，最多取 24 个查询词，避免 IN 列表过长；
      2. 在 chunk_term 中按词项召回候选分块，同时 JOIN doc_chunk 取正文；
      3. 权限与来源存活条件仍写在 SQL 的 WHERE 中，
         不把无权数据取回内存后再过滤；
      4. 用文档频率 df、语料总量 N 和平均长度 avgdl 计算 BM25 得分，
         并对查询词覆盖情况做归一化，得到 0~1 的置信度。
    返回 10 列：前 8 列与向量检索一致，第 9 列为得分，第 10 列为向量距离
    （关键词分支没有向量距离，固定为 None）。
    return_conf=True 时额外返回归一化置信度，供门控混合策略判断是否转向量兜底。
    """
    terms = list(dict.fromkeys(tokenize(question)))[:24]
    if not terms:
        return ([], 0.0) if return_conf else []
    in_list = ",".join(f"'{_esc(t)}'" for t in terms)
    where = f"({_perm_where(user)}) AND {_alive_where()}"
    sql = (
        f"SELECT doc_chunk.source_type, doc_chunk.source_id, doc_chunk.chunk_index, "
        f"doc_chunk.content, doc_chunk.owner_id, doc_chunk.course_id, "
        f"doc_chunk.visibility, doc_chunk.chunk_id, ct.term, ct.tf "
        f"FROM chunk_term ct "
        f"JOIN doc_chunk ON ct.chunk_id = doc_chunk.chunk_id "
        f"WHERE ct.term IN ({in_list}) AND {where} LIMIT 2000"
    )

    with db.conn() as c:
        cur = c.cursor()
        cur.execute(sql)
        rows = cur.fetchall()
        if not rows:
            return ([], 0.0) if return_conf else []

        # 文档频率 df 与语料统计 N / 平均长度, 供 BM25 使用
        cur.execute(
            f"SELECT term, COUNT(*) FROM chunk_term "
            f"WHERE term IN ({in_list}) GROUP BY term"
        )
        df = {r[0]: int(r[1]) for r in cur.fetchall()}
        cur.execute("SELECT COUNT(*), AVG(LENGTH(content)) FROM doc_chunk")
        stat = cur.fetchone()
        n_docs = int(stat[0]) if stat and stat[0] else 0
        avgdl = float(stat[1]) if stat and stat[1] else 1.0

    if n_docs <= 0:
        return ([], 0.0) if return_conf else []

    # 按 chunk 聚合词频
    docs = {}
    for r in rows:
        cid = int(r[7])
        d = docs.setdefault(cid, {"row": tuple(r[:8]), "tf": {}})
        d["tf"][r[8]] = int(r[9])

    scored = []
    for cid, d in docs.items():
        dl = len((d["row"][3] or "").encode("utf-8"))
        score = 0.0
        for term, tf in d["tf"].items():
            n = df.get(term, 1)
            idf = math.log(1 + (n_docs - n + 0.5) / (n + 0.5))
            score += idf * (tf * (BM25_K1 + 1)) / (
                tf + BM25_K1 * (1 - BM25_B + BM25_B * dl / avgdl))
        scored.append((d["row"], score))

    scored.sort(key=lambda x: -x[1])
    result = [row + (round(score, 4), None) for row, score in scored[:int(top_k)]]
    if not return_conf:
        return result

    # 置信度: Top1 实际得分 / 查询词全部命满时的理论最高分.
    # 查询里的词大多不在语料中时, 该值会很低, 说明关键词分支不可信.
    max_possible = sum(
        math.log(1 + (n_docs - df[t] + 0.5) / (df[t] + 0.5)) * (BM25_K1 + 1)
        for t in terms if df.get(t, 0) > 0
    )
    conf = float(scored[0][1]) / max_possible if max_possible > 0 else 0.0
    return result, round(conf, 4)


def _vector_rows(user, question, limit):
    """向量召回并统一成 10 列格式 (得分 = 1/(1+距离), 第 10 列为原始距离)."""
    rows = _vector_candidates(user, question, limit)
    return [tuple(r[:8]) + (round(1.0 / (1.0 + float(r[8])), 4), float(r[8]))
            for r in rows]


def _rrf_fuse(v_rows, l_rows, top_k, wv=1.0, wl=1.0):
    """朴素 RRF 融合, 保留用于和门控策略做对照实验."""
    fused = {}
    meta = {}
    for rank, r in enumerate(v_rows, 1):
        key = (r[0], r[1], r[2])
        fused[key] = fused.get(key, 0.0) + wv / (RRF_K + rank)
        meta[key] = {"row": tuple(r[:8]), "dist": r[9]}
    for rank, r in enumerate(l_rows, 1):
        key = (r[0], r[1], r[2])
        fused[key] = fused.get(key, 0.0) + wl / (RRF_K + rank)
        meta.setdefault(key, {"row": tuple(r[:8]), "dist": None})
    ordered = sorted(
        fused.items(),
        key=lambda kv: (-kv[1],
                        meta[kv[0]]["dist"] if meta[kv[0]]["dist"] is not None else 1e9),
    )
    return [meta[k]["row"] + (round(s, 4), meta[k]["dist"])
            for k, s in ordered[:int(top_k)]]


def retrieve(user, question, top_k=3, mode="hybrid"):
    """检索入口.

    mode:
      vector  — 纯向量召回 (baseline)
      bm25    — 纯关键词召回 (baseline)
      rrf     — 向量 + 关键词等权 RRF (对照, 不做门控)
      hybrid  — 门控混合 (默认):
                  BM25 置信度 >= 阈值 → 关键词结果 (术语/缩写更准)
                  置信度低          → 向量结果 (改写问法的语义兜底)

    返回列 (下标固定):
      0 source_type, 1 source_id, 2 chunk_index, 3 content,
      4 owner_id, 5 course_id, 6 visibility, 7 chunk_id,
      8 score (向量模式为 1/(1+距离), 其余为模型得分), 9 向量距离 (关键词独有为 None)
    """
    if mode == "vector":
        return _vector_rows(user, question, top_k)

    if mode == "bm25":
        return _lexical_search(user, question, top_k)

    if mode == "rrf":
        v_rows = _vector_rows(user, question, max(VECTOR_CANDIDATES, top_k))
        l_rows = _lexical_search(user, question, max(LEXICAL_CANDIDATES, top_k))
        return _rrf_fuse(v_rows, l_rows, top_k)

    # hybrid: 先看关键词置信度, 再决定走哪一路 (置信度高时不做向量计算)
    l_rows, conf = _lexical_search(
        user, question, max(LEXICAL_CANDIDATES, top_k), return_conf=True)
    if not l_rows:
        return _vector_rows(user, question, top_k)
    if conf >= HYBRID_MIN_LEXICAL_CONFIDENCE:
        return l_rows[:int(top_k)]
    return _vector_rows(user, question, top_k)


def retrieve_with_meta(user, question, top_k=3, mode="hybrid"):
    """检索并返回可解释信息: 实际生效的分支、关键词置信度与阈值.

    返回 (rows, meta); rows 列定义与 retrieve() 一致.
    meta = {mode, branch, confidence, threshold, reason}
    """
    if mode == "vector":
        return _vector_rows(user, question, top_k), {
            "mode": "vector", "branch": "vector", "confidence": None,
            "threshold": None, "reason": "纯向量语义检索"}

    if mode == "bm25":
        rows, conf = _lexical_search(user, question, top_k, return_conf=True)
        return rows, {
            "mode": "bm25", "branch": "lexical", "confidence": conf,
            "threshold": None, "reason": "纯关键词 BM25 检索"}

    if mode == "rrf":
        v_rows = _vector_rows(user, question, max(VECTOR_CANDIDATES, top_k))
        l_rows = _lexical_search(user, question, max(LEXICAL_CANDIDATES, top_k))
        return _rrf_fuse(v_rows, l_rows, top_k), {
            "mode": "rrf", "branch": "fused", "confidence": None,
            "threshold": None, "reason": "向量与关键词等权 RRF 融合"}

    # hybrid: 门控策略, 记录置信度与最终走向, 供页面解释
    l_rows, conf = _lexical_search(
        user, question, max(LEXICAL_CANDIDATES, top_k), return_conf=True)
    threshold = HYBRID_MIN_LEXICAL_CONFIDENCE
    if not l_rows:
        return _vector_rows(user, question, top_k), {
            "mode": "hybrid", "branch": "vector", "confidence": 0.0,
            "threshold": threshold, "reason": "关键词无命中，转语义召回"}
    if conf >= threshold:
        return l_rows[:int(top_k)], {
            "mode": "hybrid", "branch": "lexical", "confidence": conf,
            "threshold": threshold, "reason": "关键词置信度达到阈值，优先精确匹配"}
    return _vector_rows(user, question, top_k), {
        "mode": "hybrid", "branch": "vector", "confidence": conf,
        "threshold": threshold, "reason": "关键词置信度不足，语义向量兜底"}


def get_chunk_context(user, chunk_id):
    """取单个片段及同来源的全部片段; 无权限或已失效时返回 None."""
    where = f"({_perm_where(user)}) AND {_alive_where()}"
    with db.conn() as c:
        cur = c.cursor()
        cur.execute(
            f"SELECT source_type, source_id, chunk_index, content, owner_id, "
            f"course_id, visibility FROM doc_chunk "
            f"WHERE chunk_id={int(chunk_id)} AND {where}")
        row = cur.fetchone()
        if row is None:
            return None
        cur.execute(
            f"SELECT chunk_index, content FROM doc_chunk "
            f"WHERE source_type='{row[0]}' AND source_id={int(row[1])} "
            f"ORDER BY chunk_index")
        siblings = cur.fetchall()
    return {"row": row, "siblings": siblings}


def get_source_title(source_type, source_id):
    """取引用来源标题, 供 P5 拼接引用. 四类来源各查各表."""
    table = {
        "teacher_material": "teacher_material",
        "student_material": "student_material",
        "student_note": "student_note",
        "teacher_note": "teacher_note",
    }.get(source_type)
    if table is None:
        return "(来源已删除)"
    key = "material_id" if source_type.endswith("_material") else "note_id"
    with db.conn() as c:
        cur = c.cursor()
        cur.execute(f"SELECT title FROM {table} WHERE {key}={int(source_id)}")
        row = cur.fetchone()
    return row[0] if row else "(来源已删除)"


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "rebuild":
        print("[rag_index] 全量重建索引...")
        n, m = rebuild_all()
        print(f"[rag_index] 完成: note chunks={n}, material chunks={m}")
    import db
    db.close()  # 显式落盘
