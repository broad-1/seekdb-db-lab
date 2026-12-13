"""中文/多语言嵌入后端 (384 维, 与 doc_chunk.embedding VECTOR(384) 对齐).

为什么不用 pyseekdb 默认模型:
    默认的 all-MiniLM-L6-v2 是英文模型, 对中文课程语料的语义区分度很低
    (评测集上纯向量 Recall@5 仅 0.767). 这里换成多语言句向量模型
    paraphrase-multilingual-MiniLM-L12-v2, 维度仍为 384, 不需要改表结构.

依赖: onnxruntime + tokenizers (pyseekdb 已经间接依赖, 无需新增重型包).
模型首次使用时自动下载到 ~/.cache/pyseekdb/zh_embedding/ (约 130MB), 之后离线可用.
可用环境变量覆盖:
    EMBEDDING_BACKEND=minilm   强制回退 pyseekdb 默认英文模型
    HF_ENDPOINT=https://...    自定义模型下载镜像
    SEEKDB_EMBED_CACHE=...     自定义模型缓存目录
"""
import os
import shutil
import urllib.request

MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2"
DIMENSION = 384
MAX_TOKENS = 128          # 该模型的位置编码上限
BATCH_SIZE = 16

DEFAULT_HF = "https://hf-mirror.com"
CACHE_DIR = os.getenv(
    "SEEKDB_EMBED_CACHE",
    os.path.expanduser(f"~/.cache/pyseekdb/zh_embedding/{MODEL_NAME}"),
)
FILES = ("tokenizer.json", "onnx/model_quantized.onnx")


def _download(url, dest):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmp = dest + ".part"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=180) as resp, open(tmp, "wb") as f:
        shutil.copyfileobj(resp, f, length=1024 * 1024)
    os.replace(tmp, dest)


def ensure_model_files():
    base = os.getenv("HF_ENDPOINT", DEFAULT_HF).rstrip("/")
    base = f"{base}/Xenova/{MODEL_NAME}/resolve/main"
    for rel in FILES:
        dest = os.path.join(CACHE_DIR, rel)
        if os.path.exists(dest) and os.path.getsize(dest) > 0:
            continue
        print(f"[zh_embedder] 下载 {rel} ...")
        _download(f"{base}/{rel}", dest)


class ZhEmbedder:
    dimension = DIMENSION

    def __init__(self):
        self._session = None
        self._tokenizer = None

    def _ensure(self):
        if self._session is not None:
            return
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        ensure_model_files()
        self._np = np
        model_path = os.path.join(CACHE_DIR, "onnx/model_quantized.onnx")
        self._session = ort.InferenceSession(
            model_path, providers=["CPUExecutionProvider"])
        tok = Tokenizer.from_file(os.path.join(CACHE_DIR, "tokenizer.json"))
        tok.enable_truncation(max_length=MAX_TOKENS)
        tok.enable_padding(pad_id=tok.token_to_id("<pad>") or 0, pad_token="<pad>")
        self._tokenizer = tok

    def __call__(self, texts):
        if isinstance(texts, str):
            texts = [texts]
        self._ensure()
        np = self._np
        out = []
        for start in range(0, len(texts), BATCH_SIZE):
            batch = list(texts[start:start + BATCH_SIZE])
            encs = self._tokenizer.encode_batch(batch)
            ids = np.array([e.ids for e in encs], dtype=np.int64)
            mask = np.array([e.attention_mask for e in encs], dtype=np.int64)
            feed = {"input_ids": ids, "attention_mask": mask}
            if any(i.name == "token_type_ids" for i in self._session.get_inputs()):
                feed["token_type_ids"] = np.array(
                    [e.type_ids for e in encs], dtype=np.int64)
            hidden = self._session.run(None, feed)[0]
            if hidden.ndim == 3:
                # 按 attention_mask 做均值池化，padding 位置不参与句子向量计算。
                m = mask.astype(np.float32)[..., None]
                vec = (hidden * m).sum(axis=1) / np.clip(m.sum(axis=1), 1e-9, None)
            else:
                vec = hidden
            # L2 归一化统一向量长度，后续数据库可用 L2_DISTANCE 比较语义距离。
            vec = vec / np.clip(np.linalg.norm(vec, axis=1, keepdims=True), 1e-9, None)
            out.extend(vec.tolist())
        return out


_embedder = None


def get_zh_embedder():
    global _embedder
    if _embedder is None:
        _embedder = ZhEmbedder()
    return _embedder
