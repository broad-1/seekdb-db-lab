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
import db

# ---- 嵌入 ----
_ef = None


def get_embedder():
    global _ef
    if _ef is None:
        import pyseekdb
        _ef = pyseekdb.get_default_embedding_function()
    return _ef


def embed(texts):
    """返回 list[list[float]]; 单条输入也包成 list."""
    if isinstance(texts, str):
        texts = [texts]
    return get_embedder()(texts)


def EMBEDDING_DIM():
    return get_embedder().dimension


# ---- 切块 ----
def chunk_text(text, size=300, overlap=50):
    """按字符切块 (中文友好), 带 overlap. 空文本返回 []."""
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
def _write_chunks(source_type, source_id, owner_id, course_id, visibility, text):
    """先删旧 chunk, 再切块+嵌入+写入. 返回写入 chunk 数 (0 表示无文本)."""
    chunks = chunk_text(text)
    if not chunks:
        delete_chunks(source_type, source_id)
        return 0
    vecs = embed(chunks)
    with db.conn() as c:
        cur = c.cursor()
        cur.execute("BEGIN")
        try:
            cur.execute(
                f"DELETE FROM doc_chunk WHERE source_type='{_esc(source_type)}' "
                f"AND source_id={int(source_id)}"
            )
            for i, (ch, vec) in enumerate(zip(chunks, vecs)):
                v = _vec_literal(vec)
                cur.execute(
                    f"INSERT INTO doc_chunk "
                    f"(source_type, source_id, owner_id, course_id, visibility, "
                    f"chunk_index, content, embedding) VALUES "
                    f"('{_esc(source_type)}', {int(source_id)}, {int(owner_id)}, "
                    f"{int(course_id)}, '{_esc(visibility)}', {i}, "
                    f"'{_esc(ch)}', {v})"
                )
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise
    return len(chunks)


def delete_chunks(source_type, source_id):
    with db.conn() as c:
        cur = c.cursor()
        cur.execute(
            f"DELETE FROM doc_chunk WHERE source_type='{_esc(source_type)}' "
            f"AND source_id={int(source_id)}"
        )


# ---- 按源重建 ----
def reindex_note(note_id):
    with db.conn() as c:
        cur = c.cursor()
        cur.execute(
            f"SELECT note_id, student_id, course_id, title, content "
            f"FROM note WHERE note_id={int(note_id)}"
        )
        row = cur.fetchone()
    if not row:
        return 0
    text = f"{row[3]}\n{row[4] or ''}"
    return _write_chunks("note", note_id, owner_id=row[1],
                         course_id=row[2], visibility="private", text=text)


def reindex_material(material_id):
    with db.conn() as c:
        cur = c.cursor()
        cur.execute(
            f"SELECT material_id, uploader_id, course_id, title, description, "
            f"file_path, status, visibility FROM material WHERE material_id={int(material_id)}"
        )
        row = cur.fetchone()
    if not row or row[6] != "active":
        # 不存在或已软删除: 清掉其 chunk
        delete_chunks("material", material_id)
        return 0
    body = extract_text(row[5])
    text = f"{row[3]}\n{row[4] or ''}\n{body}"
    return _write_chunks("material", material_id, owner_id=row[1],
                         course_id=row[2], visibility=row[7], text=text)
    return _write_chunks("material", material_id, owner_id=row[1],
                         course_id=row[2], visibility="course", text=text)


# ---- 全量重建 ----
def rebuild_all():
    """遍历所有 note + 所有 active material, 全量重建索引.
    供初始化或修复时使用. 返回 (note_n, material_n)."""
    with db.conn() as c:
        cur = c.cursor()
        cur.execute("SELECT note_id FROM note ORDER BY note_id")
        note_ids = [r[0] for r in cur.fetchall()]
        cur.execute("SELECT material_id FROM material WHERE status='active' ORDER BY material_id")
        mat_ids = [r[0] for r in cur.fetchall()]
    n = m = 0
    for nid in note_ids:
        n += reindex_note(nid)
    for mid in mat_ids:
        m += reindex_material(mid)
    # 清理孤儿 chunk (来源已删除/已软删除), 防止重建后旧内容仍被检索
    with db.conn() as c:
        cur = c.cursor()
        cur.execute(
            "DELETE FROM doc_chunk WHERE source_type='material' AND source_id NOT IN "
            "(SELECT material_id FROM material WHERE status='active')")
        cur.execute(
            "DELETE FROM doc_chunk WHERE source_type='note' AND source_id NOT IN "
            "(SELECT note_id FROM note)")
    return n, m


# ---- 检索 (P5 复用) ----
def _perm_where(user):
    """user = (user_id, username, role). 生成权限过滤的 WHERE 片段 (不带外层 WHERE)."""
    uid, role = user[0], user[2]
    if role == "student":
        # 我选的课里教师公开资料 ∪ 我自己的笔记
        return (
            f"(course_id IN (SELECT course_id FROM enrollment "
            f"WHERE student_id={int(uid)} AND status='active') AND visibility='course') "
            f"OR (owner_id={int(uid)} AND visibility='private')"
        )
    if role == "teacher":
        # 我教的课里的公开资料
        return (
            f"course_id IN (SELECT course_id FROM course WHERE teacher_id={int(uid)}) "
            f"AND visibility='course'"
        )
    return "1=0"


def _alive_where():
    """来源存活校验: 资料已软删除 / 笔记已删除时, 其 chunk 不应再被检索.
    doc_chunk 是多态弱关联 (无外键), 清理靠应用层, 这里再做一层兜底."""
    return (
        "((source_type='material' AND EXISTS ("
        "SELECT 1 FROM material m WHERE m.material_id=doc_chunk.source_id "
        "AND m.status='active')) OR (source_type='note' AND EXISTS ("
        "SELECT 1 FROM note n WHERE n.note_id=doc_chunk.source_id)))"
    )


def retrieve(user, question, top_k=3):
    """权限过滤 + 来源存活校验 + 向量排序 同一条 SQL 下推.

    返回列 (下标固定, P5 依赖):
      0 source_type, 1 source_id, 2 chunk_index, 3 content,
      4 owner_id, 5 course_id, 6 visibility, 7 chunk_id, 8 distance
    """
    vec = embed([question])[0]
    v = _vec_literal(vec)
    where = f"({_perm_where(user)}) AND {_alive_where()}"
    sql = (
        f"SELECT source_type, source_id, chunk_index, content, owner_id, "
        f"course_id, visibility, chunk_id, L2_DISTANCE(embedding, {v}) "
        f"FROM doc_chunk WHERE {where} "
        f"ORDER BY L2_DISTANCE(embedding, {v}) LIMIT {int(top_k)}"
    )
    with db.conn() as c:
        cur = c.cursor()
        cur.execute(sql)
        return cur.fetchall()


def get_source_title(source_type, source_id):
    """取引用来源标题, 供 P5 拼接引用."""
    with db.conn() as c:
        cur = c.cursor()
        if source_type == "note":
            cur.execute(f"SELECT title FROM note WHERE note_id={int(source_id)}")
        else:
            cur.execute(f"SELECT title FROM material WHERE material_id={int(source_id)}")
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
