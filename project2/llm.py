"""P5 LLM 客户端 —— DeepSeek (OpenAI 兼容接口)

设计要点:
  1. 只用标准库 urllib, 不引入额外依赖.
  2. API Key 走环境变量 DEEPSEEK_API_KEY, 绝不写进源码.
  3. 无 Key / 调用失败时降级为"抽取式回答"(直接汇总检索片段),
     保证课堂演示和离线环境也能跑通完整链路 (检索 → 引用 → 入库).
  4. 环境变量可覆盖: DEEPSEEK_BASE_URL / DEEPSEEK_MODEL / LLM_TIMEOUT.
"""
import json
import os
import urllib.error
import urllib.request

_ENV_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")


def _load_env_file(path=_ENV_FILE):
    """读取同目录 .env（KEY=VALUE，每行一条），已存在的环境变量优先."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k, v = k.strip(), v.strip().strip('"').strip("'")
                if k and v and k not in os.environ:
                    os.environ[k] = v
    except FileNotFoundError:
        pass


_load_env_file()

BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-flash")
TIMEOUT = int(os.getenv("LLM_TIMEOUT", "40"))

SYSTEM_PROMPT = (
    "你是一名课程学习助手。请严格依据【参考资料】回答用户问题，"
    "不得编造资料中没有的内容；用中文作答，条理清晰。"
    "每处引用资料的地方用 [编号] 标注，编号与参考资料一致。"
    "如果参考资料不足以回答，请明确说明“资料中没有相关内容”，"
    "并指出可以补充查阅哪些课程资料或笔记。"
)


def api_key():
    return os.getenv("DEEPSEEK_API_KEY", "").strip()


def is_available():
    return bool(api_key())


def _chat(messages, temperature=0.2):
    """调用 /chat/completions, 返回字符串内容."""
    key = api_key()
    if not key:
        raise RuntimeError("未配置 DEEPSEEK_API_KEY")
    url = BASE_URL.rstrip("/") + "/chat/completions"
    payload = json.dumps({
        "model": MODEL,
        "messages": messages,
        "temperature": temperature,
        "stream": False,
    }).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "ignore")[:300]
        except Exception:
            pass
        raise RuntimeError(f"HTTP {e.code}: {detail or e.reason}")
    return data["choices"][0]["message"]["content"]


def build_prompt(question, contexts):
    """把已授权的检索片段编号后交给模型，约束回答只能依据这些资料。"""
    blocks = []
    for c in contexts:
        blocks.append(
            f"[{c['no']}] 来源：{c['title']}（{c['kind']}，课程：{c['course']}）\n{c['content']}"
        )
    return (
        "【参考资料】\n" + "\n\n".join(blocks)
        + f"\n\n【问题】\n{question}\n\n"
        + "请基于上述参考资料作答，并在引用处标注 [编号]。"
    )


def answer(question, contexts):
    """返回 (answer_text, used_llm)."""
    if not contexts:
        return ("在你可以访问的课程资料与笔记中，没有找到与这个问题相关的内容。\n"
                "可以尝试换一种问法，或先到相关课程页上传/撰写资料后再提问。"), False

    if not is_available():
        return _fallback_answer(question, contexts), False

    try:
        text = _chat([
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_prompt(question, contexts)},
        ])
        text = (text or "").strip()
        if not text:
            return _fallback_answer(question, contexts), False
        return text, True
    except Exception as e:
        msg = str(e).replace(api_key(), "***") if api_key() else str(e)
        print(f"[llm] 调用失败, 降级为检索摘要: {msg}")
        # 页面上只给简短提示, 具体原因只进服务端日志 (避免内部信息落库外显)
        return (_fallback_answer(question, contexts)
                + "\n\n> 注：大模型暂不可用，以上为检索摘要。"), False


def _fallback_answer(question, contexts):
    """抽取式回答: 直接汇总 Top 片段, 保证无 Key 也有可用输出."""
    lines = [
        "（当前未启用大模型，以下为基于向量检索的资料摘要）",
        f"针对「{question}」，在你的可访问资料中找到以下内容：",
        "",
    ]
    for c in contexts:
        snippet = (c["content"] or "").replace("\n", " ").strip()
        if len(snippet) > 160:
            snippet = snippet[:160] + "…"
        lines.append(f"[{c['no']}] 《{c['title']}》（{c['course']}）")
        lines.append(f"    {snippet}")
        lines.append("")
    lines.append("建议打开上列来源查看完整内容。")
    return "\n".join(lines)
