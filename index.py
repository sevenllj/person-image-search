"""
第1步：建库 — 图片→QwenVL打标→写入SQLite
"""

import dashscope
import base64
import json
import os
import sqlite3
import sys
import time
from dashscope import MultiModalConversation

API_KEY = os.environ.get("DASHSCOPE_API_KEY")
if not API_KEY:
    print("❌ export DASHSCOPE_API_KEY='sk-xxx'")
    sys.exit(1)

DB_PATH = os.path.join(os.path.dirname(__file__), "person_search.db")

SYSTEM_PROMPT = """分析图片中人物的外观，仅返回JSON，不要其他文字。
严格按此格式输出：
{
  "上衣类型": "T恤/衬衫/卫衣/外套/西装/夹克/毛衣/POLO衫/连帽衫/背心/连衣裙/其他/无法判断",
  "下装类型": "牛仔裤/休闲裤/西裤/短裤/裙子/运动裤/工装裤/阔腿裤/短裙/长裙/其他/无法判断",
  "上衣颜色": "中文颜色",
  "下装颜色": "中文颜色",
  "发型": "短发/长发/中长发/马尾/丸子头/辫子/卷发/光头/寸头/披肩发/其他/无法判断",
  "是否戴眼镜": false,
  "是否戴帽子": false,
  "是否戴口罩": false,
  "动作": "站立/行走/坐姿/跑步/跳跃/举手/蹲下/倚靠/手持物品/其他"
}"""


def encode_image(path):
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def clean_json(text):
    text = text.strip()
    for prefix in ["```json", "```JSON", "```"]:
        if text.startswith(prefix):
            text = text[len(prefix):]
    for suffix in ["```"]:
        if text.endswith(suffix):
            text = text[:-len(suffix)]
    return text.strip()

def parse_tags(img_path, model="qwen-vl-plus"):
    """调千问VL → 返回结构化字典"""
    t_encode = time.time()
    b64 = encode_image(img_path)
    t_encode_end = time.time()
    ext = os.path.splitext(img_path)[1].lower()
    mime = "image/jpeg" if ext in (".jpg", ".jpeg") else "image/png"

    for attempt in range(3):
        try:
            t_api = time.time()
            resp = MultiModalConversation.call(
                model=model,
                messages=[
                    {"role": "system", "content": [{"type": "text", "text": SYSTEM_PROMPT}]},
                    {"role": "user", "content": [
                        {"image": f"data:{mime};base64,{b64}"},
                        {"text": "分析这个人物的外观"}
                    ]}
                ],
                api_key=API_KEY,
                result_format="message"
            )
            t_api_end = time.time()
            if resp.status_code == 200:
                t_parse = time.time()
                text = resp.output.choices[0].message.content[0]["text"]
                text = clean_json(text)
                result = json.loads(text)
                t_parse_end = time.time()
                if isinstance(result, dict):
                    total = time.time() - t_encode
                    print(f"  ⏱ 编码:{t_encode_end-t_encode:.3f}s  API:{t_api_end-t_api:.3f}s  解析:{t_parse_end-t_parse:.3f}s  总计:{total:.2f}s")
                    return result
                else:
                    print(f"  unexpected format (type={type(result).__name__})")
            else:
                print(f"  API error: {resp.message}")
        except Exception as e:
            print(f"  retry {attempt+1}: {e}")
            time.sleep(2)
    return None


def init_db():
    con = sqlite3.connect(DB_PATH)
    con.execute("""
        CREATE TABLE IF NOT EXISTS persons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            image_path TEXT UNIQUE,
            image_b64 TEXT,
            coat_type TEXT,
            pants_type TEXT,
            coat_color TEXT,
            pants_color TEXT,
            hairstyle TEXT,
            has_glasses INTEGER DEFAULT 0,
            has_hat INTEGER DEFAULT 0,
            has_mask INTEGER DEFAULT 0,
            action TEXT
        )
    """)
    con.execute("PRAGMA journal_mode=WAL")
    con.commit()
    return con


def insert(con, img_path, tags):
    b64 = encode_image(img_path)
    con.execute("""
        INSERT OR REPLACE INTO persons
        (image_path, image_b64, coat_type, pants_type, coat_color, pants_color,
         hairstyle, has_glasses, has_hat, has_mask, action)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)
    """, (
        os.path.basename(img_path), b64,
        tags.get("上衣类型", ""), tags.get("下装类型", ""),
        tags.get("上衣颜色", ""), tags.get("下装颜色", ""),
        tags.get("发型", ""),
        1 if tags.get("是否戴眼镜") else 0,
        1 if tags.get("是否戴帽子") else 0,
        1 if tags.get("是否戴口罩") else 0,
        tags.get("动作", ""),
    ))
    con.commit()


def batch_index(image_dir, model="qwen-vl-plus"):
    con = init_db()
    images = sorted(f for f in os.listdir(image_dir)
                    if f.lower().endswith((".jpg", ".jpeg", ".png", ".webp")))

    print(f"📦 共 {len(images)} 张图片，开始打标建库...\n")
    for i, img in enumerate(images, 1):
        path = os.path.join(image_dir, img)
        print(f"[{i}/{len(images)}] {img} ...", end=" ", flush=True)
        tags = parse_tags(path, model)
        if tags:
            insert(con, path, tags)
            print(f"✅ {tags.get('上衣类型','?')} / {tags.get('上衣颜色','?')} / {tags.get('发型','?')}")
        else:
            print("❌ 失败")
        time.sleep(0.3)

    con.close()
    print(f"\n✅ 建库完成 → {DB_PATH}")
    show_db()


def show_db():
    con = sqlite3.connect(DB_PATH)
    rows = con.execute("SELECT image_path, coat_type, pants_type, coat_color, pants_color, hairstyle, has_glasses, has_hat, has_mask, action FROM persons").fetchall()
    con.close()
    print(f"\n{'='*75}")
    print(f"{'图片':<22} {'上衣':<8} {'下装':<8} {'上衣色':<8} {'下装色':<8} {'发型':<8} {'镜':>3} {'帽':>3} {'罩':>3} 动作")
    print(f"{'='*75}")
    for r in rows:
        print(f"{r[0]:<22} {r[1]:<8} {r[2]:<8} {r[3]:<8} {r[4]:<8} {r[5]:<8} {'✅' if r[6] else '❌':>3} {'✅' if r[7] else '❌':>3} {'✅' if r[8] else '❌':>3} {r[9]}")


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("image_dir", nargs="?", default="demo_images")
    p.add_argument("--model", default="qwen-vl-plus")
    args = p.parse_args()
    batch_index(args.image_dir, args.model)
