"""Local case retrieval. Remote embedding requires explicit opt-in."""
import argparse
import json
import math
import re
import sqlite3
import unicodedata
from collections import Counter
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "knowledge"
DB = ROOT / "index.sqlite3"
MODEL = "text-embedding-3-small"


def sections(path):
    if path.suffix.lower() == ".pdf":
        import pymupdf
        with pymupdf.open(path) as pdf:
            if pdf.needs_pass:
                raise ValueError("请先解密 PDF")
            for page in pdf:
                yield f"第 {page.number + 1} 页", page.get_text(sort=True)
        return
    raw = path.read_text(encoding="utf-8-sig")
    pattern = r"^#{1,6}[ \t]+(.+)$" if path.suffix.lower() == ".md" else r"(?!)"
    start, title = 0, "正文"
    for m in re.finditer(pattern, raw, re.M):
        yield title, raw[start:m.start()]
        title, start = m[1].strip(), m.end()
    yield title, raw[start:]


def split(text):
    text = text.strip()
    while len(text) > 480:
        end = max(text.rfind(c, 240, 480) for c in "。！？\n") + 1 or 480
        yield text[:end]
        text = text[end-48:]
    if text:
        yield text


def documents(root):
    for folder in ("library", "public", "local"):
        base = root / folder
        for path in sorted(base.rglob("*")):
            if (not path.is_file() or path.suffix.lower() not in {".md", ".txt", ".pdf"}
                    or not path.resolve().is_relative_to(root.resolve())):
                continue
            # D1 kept the shipped documents under local/. Keep that copy private.
            if folder == "local":
                published = root / "public" / path.relative_to(base)
                if published.is_file() and published.resolve().is_relative_to(root.resolve()):
                    if path.suffix.lower() == ".pdf":
                        same = published.read_bytes() == path.read_bytes()
                    else:
                        same = (published.read_text(encoding="utf-8-sig").rstrip() ==
                                path.read_text(encoding="utf-8-sig").rstrip())
                    if same:
                        continue
                    raise ValueError(f"本地文件 {path.name} 与同名公开资料不同，请核对后移出或重命名")
            name = path.relative_to(root).as_posix()
            try:
                i = 0
                for title, body in sections(path):
                    for chunk in split(body):
                        i += 1
                        yield (name, title, i, chunk)
                if not i:
                    raise ValueError("无可提取文本，请检查空文件或先做 OCR")
            except Exception as err:
                raise ValueError(f"{name} 无法导入，{err}") from err


def unit(vector):
    size = math.hypot(*vector)
    if not size or not math.isfinite(size):
        raise ValueError("向量无效")
    return [x / size for x in vector]


def embed(client, texts):
    result = client.embeddings.create(model=MODEL, input=texts, dimensions=512)
    entries = sorted(result.data, key=lambda x: x.index)
    if [x.index for x in entries] != list(range(len(texts))):
        raise ValueError("向量结果不完整")
    return [unit(x.embedding) for x in entries]


def build(root=ROOT, db=DB, client=None):
    rows = list(documents(root))
    if not rows:
        raise ValueError("没有可索引的文档")
    vectors = [None] * len(rows)
    if client is not None:
        for j in range(0, len(rows), 32):
            batch = [r[1][:100] + "\n" + r[3] for r in rows[j:j+32]]
            vectors[j:j+len(batch)] = [json.dumps(v) for v in embed(client, batch)]
    with closing(sqlite3.connect(db)) as con, con:
        con.execute("BEGIN IMMEDIATE")
        con.execute("DROP TABLE IF EXISTS chunks")
        con.execute("""CREATE TABLE chunks(source TEXT, section TEXT, pos INTEGER,
                    body TEXT, vector TEXT, model TEXT, PRIMARY KEY(source,pos))""")
        con.executemany("INSERT INTO chunks VALUES(?,?,?,?,?,?)",
                        [(*r, v, MODEL if v else None) for r,v in zip(rows, vectors)])
    return len(rows)


def index_status(db=DB):
    if not Path(db).is_file():
        return 0, 0
    with closing(sqlite3.connect(db)) as con:
        return con.execute(
            "SELECT COUNT(*), COUNT(CASE WHEN model=? AND vector IS NOT NULL THEN 1 END) FROM chunks",
            (MODEL,)
        ).fetchone()


def terms(text):
    text = unicodedata.normalize("NFKC", text).lower()
    for word in re.findall(r"[\u3400-\u9fff]+|[a-z0-9]+", text):
        if word.isascii():
            yield word
        else:
            for n in (2, 3):
                for i in range(len(word)-n+1):
                    yield word[i:i+n]


def query_terms(query):
    """Expand conversational cash handoffs locally, keeping the embedding input intact."""
    text = unicodedata.normalize("NFKC", query)
    keys = set(terms(text))
    keys.discard("的人")
    if "个人" not in text.replace("有个人", "").replace("一个人", ""):
        keys.discard("个人")
    if "装修" in text and "尾款" in text:
        keys.update(terms("装修尾款"))
    cash = re.search(r"取现|取款|取钱|现金|取出|钱取|钱拿出来", text)
    handoff = re.search(r"交给|交到|交接|送给|送到|送去|转交|带给|上门取|来拿|来收", text)
    driver = re.search(r"司机|开车|网约车|出租车|来接我", text)
    paid = re.search(
        r"报酬|佣金|辛苦费|好处费|跑腿费|提成|给我[零一二两三四五六七八九十百千万0-9]+[元块]", text
    )
    if cash and handoff and (driver or paid):
        keys.update(("现金", "交接", "取现"))
        if driver:
            keys.add("司机")
        if paid:
            keys.update(("辛苦费", "报酬"))
    return keys


def search(query, db=DB, client=None, limit=3, *, include_score=False):
    query = query.strip()
    if not 1 <= len(query) <= 500:
        raise ValueError("请填写 1 到 500 字的检索内容")
    if not Path(db).is_file():
        raise ValueError("请先运行 python knowledge.py build")
    with closing(sqlite3.connect(db)) as con:
        rows = con.execute("SELECT * FROM chunks ORDER BY source,pos").fetchall()
    if not rows:
        raise ValueError("索引为空，请先构建索引")
    counts = [Counter(terms(title+" "+title+" "+body)) for _,title,_,body,_,_ in rows]
    df = Counter(t for doc in counts for t in doc)
    keys = query_terms(query)
    avg = sum(map(Counter.total, counts)) / len(rows) or 1
    scores = []
    for doc in counts:
        norm = 1.2 * (0.25 + 0.75 * doc.total()/avg)
        scores.append(sum(math.log((len(rows)+1)/(df[k]+0.5))*doc[k]*2.2/(doc[k]+norm)
                          for k in keys.intersection(doc)))
    if client is not None:
        if any(r[5] != MODEL or not r[4] for r in rows):
            raise ValueError("请先运行 python knowledge.py build --online")
        vector = embed(client, [query])[0]
        scale = max(scores) or 1
        for i, row in enumerate(rows):
            sim = sum(a*b for a,b in zip(vector, json.loads(row[4]), strict=True))
            scores[i] = 0.45*scores[i]/scale + 0.55*(sim if sim >= 0.32 else 0)
    cutoff = max(scores) * 0.2
    hits = []
    for i in sorted(range(len(rows)), key=scores.__getitem__, reverse=True):
        if scores[i] <= 0 or scores[i] < cutoff or len(hits) >= limit:
            break
        name, title, pos, body = rows[i][:4]
        hits.append(dict(source=name, section=title, chunk=pos, text=body))
        if include_score:
            hits[-1]["score"] = scores[i]
    return hits


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["build","search"])
    parser.add_argument("query", nargs="?")
    parser.add_argument("--online", action="store_true", help="发送文档或查询至 OpenAI，可能计费")
    args = parser.parse_args()
    if args.action == "build" and args.query is not None:
        parser.error("build 不接受查询文本")
    sdk = None
    if args.online:
        import os
        from dotenv import load_dotenv
        from openai import OpenAI
        load_dotenv(ROOT.parent / ".env")
        if not os.getenv("OPENAI_API_KEY", "").strip():
            parser.error("请在 .env 设置 OPENAI_API_KEY")
        sdk = OpenAI(base_url="https://api.openai.com/v1", timeout=45, max_retries=1)
    try:
        if args.action == "build":
            print("索引完成，片段数", build(client=sdk))
            print("向量模型 " + MODEL if sdk else "仅本地关键词索引")
        else:
            matches = search(args.query or "", client=sdk)
            if not matches:
                print("没有匹配资料")
            for hit in matches:
                print("{source} · {section} · 片段 {chunk}\n{text}\n".format(**hit))
    except (ValueError, sqlite3.Error) as err:
        parser.error(str(err))
    except Exception as err:
        if sdk is None:
            raise
        from openai import OpenAIError
        if not isinstance(err, OpenAIError):
            raise
        parser.error(f"向量服务请求失败（{type(err).__name__}），请检查网络、密钥、权限和额度")
