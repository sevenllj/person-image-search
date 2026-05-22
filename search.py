"""
第2步：查询 — 文字→QwenVL解析→SQL匹配→返回图片
"""

import dashscope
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

PARSE_PROMPT = """你将用户的自然语言查询解析为结构化筛选条件，用于匹配人物标签数据库。

合法字段：
- 上衣类型: T恤/衬衫/卫衣/外套/西装/夹克/毛衣/POLO衫/连帽衫/背心/连衣裙/其他
- 下装类型: 牛仔裤/休闲裤/西裤/短裤/裙子/运动裤/工装裤/阔腿裤/短裙/长裙/其他
- 上衣颜色: 中文颜色
- 下装颜色: 中文颜色
- 发型: 短发/长发/中长发/马尾/丸子头/辫子/卷发/光头/寸头/披肩发/其他
- 是否戴眼镜: true/false
- 是否戴帽子: true/false
- 是否戴口罩: true/false
- 动作: 站立/行走/坐姿/跑步/跳跃/举手/蹲下/倚靠/手持物品/其他

规则：
1. 只输出JSON字典，只包含用户**明确提到**的字段
2. 不推断未提到的字段
3. 用户说"男性"或"女性"时，只输出空字典 {{}}，不做性别推断
4. 用户说"戴眼镜"→ 是否戴眼镜: true；"没戴眼镜"→ 是否戴眼镜: false
5. 颜色用中文（白/黑/红/蓝/灰/绿/黄/粉/紫/棕等）

示例：
Q: "白色上衣的女生" → {{"上衣颜色": "白色"}}
Q: "戴帽子的短发男性" → {{"是否戴帽子": true, "发型": "短发"}}
Q: "红色连衣裙的长发女性" → {{"上衣类型": "连衣裙", "上衣颜色": "红色", "发型": "长发"}}
Q: "戴口罩的人" → {{"是否戴口罩": true}}

现在解析用户的查询："""


def parse_query(nl_query):
    """自然语言→结构化筛选条件"""
    resp = MultiModalConversation.call(
        model="qwen-vl-plus",
        messages=[
            {"role": "system", "content": [{"type": "text", "text": PARSE_PROMPT}]},
            {"role": "user", "content": [{"text": nl_query}]}
        ],
        api_key=API_KEY,
        result_format="message"
    )
    if resp.status_code == 200:
        text = resp.output.choices[0].message.content[0]["text"]
        text = text.strip()
        for prefix in ["```json", "```JSON", "```"]:
            if text.startswith(prefix):
                text = text[len(prefix):]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()
        return json.loads(text)
    return {}


def build_sql(criteria):
    """筛选条件→SQL WHERE"""
    if not criteria:
        return None, []

    mapping = {
        "上衣类型": "coat_type",
        "下装类型": "pants_type",
        "上衣颜色": "coat_color",
        "下装颜色": "pants_color",
        "发型": "hairstyle",
        "是否戴眼镜": "has_glasses",
        "是否戴帽子": "has_hat",
        "是否戴口罩": "has_mask",
        "动作": "action",
    }

    clauses = []
    params = []
    for key, val in criteria.items():
        col = mapping.get(key)
        if not col:
            continue
        if isinstance(val, bool):
            clauses.append(f"{col} = ?")
            params.append(1 if val else 0)
        else:
            clauses.append(f"{col} LIKE ?")
            params.append(f"%{val}%")

    if not clauses:
        return None, []

    return " AND ".join(clauses), params


def search(query, top_k=10):
    """文字查询→返回匹配图片列表"""
    t0 = time.time()
    criteria = parse_query(query)
    t1 = time.time()
    print(f"  ⏱ NL解析:{t1-t0:.3f}s  条件:{json.dumps(criteria, ensure_ascii=False)}")

    where, params = build_sql(criteria)
    con = sqlite3.connect(DB_PATH)

    if not where:
        rows = con.execute(
            "SELECT image_path, image_b64, coat_type, pants_type, coat_color, pants_color, "
            "hairstyle, has_glasses, has_hat, has_mask, action FROM persons"
        ).fetchall()
        print("📢 无有效筛选条件，显示全部")
    else:
        sql = f"SELECT image_path, image_b64, coat_type, pants_type, coat_color, pants_color, hairstyle, has_glasses, has_hat, has_mask, action FROM persons WHERE {where} LIMIT ?"
        rows = con.execute(sql, params + [top_k]).fetchall()
        t2 = time.time()
        print(f"  ⏱ SQL检索:{t2-t1:.4f}s  命中:{len(rows)}条")

    con.close()
    print(f"  ⏱ 总耗时:{time.time()-t0:.2f}s")
    return rows, criteria


def show_results(rows, criteria):
    if not rows:
        print("  (无匹配结果)")
        return

    print(f"\n{'='*80}")
    print(f"{'图片':<22} {'上衣':<8} {'下装':<8} {'上衣色':<8} {'下装色':<8} {'发型':<10} {'镜':>3} {'帽':>3} {'罩':>3} 动作")
    print(f"{'='*80}")
    for r in rows:
        print(f"{r[0]:<22} {r[2]:<8} {r[3]:<8} {r[4]:<8} {r[5]:<8} {r[6]:<10} {'✅' if r[7] else '❌':>3} {'✅' if r[8] else '❌':>3} {'✅' if r[9] else '❌':>3} {r[10]}")
    print()


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("query", nargs="+", help="搜索词，如：红色上衣 女性")
    args = p.parse_args()
    query = " ".join(args.query)
    rows, criteria = search(query)
    show_results(rows, criteria)
