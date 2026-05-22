"""
端到端以文搜人 Demo — Gradio 界面
流程：上传/已有图片 → QwenVL打标 → SQLite存储 → 文字查询 → 展示匹配结果
"""
import gradio as gr
import os, sys, json, sqlite3, base64, time

API_KEY = os.environ.get("DASHSCOPE_API_KEY")
if not API_KEY:
    print("❌ export DASHSCOPE_API_KEY='sk-xxx'")
    sys.exit(1)

HERE = os.path.dirname(__file__)
DB_PATH = os.path.join(HERE, "person_search.db")

# ---------- 导入 index / search ----------
sys.path.insert(0, HERE)
import search as search_module
from index import parse_tags, insert, init_db as init_index_db

CUSTOM_CSS = """
:root { --bg: #fff; --card: #fff; --border: #ccc; }
body { background: var(--bg) !important; color: #000 !important; font-family: -apple-system, "Noto Sans SC", sans-serif !important; }
.gr-form, .gr-box, .panel, .tabs { border-radius: 0 !important; border: 1px solid var(--border) !important; background: var(--card) !important; box-shadow: none !important; }
.gr-button-primary { background: #000 !important; border: none !important; border-radius: 0 !important; color: #fff !important; font-weight: 500 !important; }
.gr-button-primary:hover { background: #333 !important; }
button { border-radius: 0 !important; }
input, textarea { border-radius: 0 !important; border: 1px solid var(--border) !important; color: #000 !important; }
footer { display: none !important; }
h1 { font-size: 22px !important; font-weight: 600 !important; letter-spacing: 3px !important; color: #000 !important; margin-bottom: 4px !important; }
h2, h3 { font-weight: 500 !important; color: #000 !important; }
label { color: #000 !important; font-size: 12px !important; font-weight: 400 !important; letter-spacing: 1px !important; }
.tab-nav button { border-radius: 0 !important; border: none !important; border-bottom: 2px solid transparent !important; background: none !important; color: #555 !important; font-size: 13px !important; letter-spacing: 1px !important; }
.tab-nav button.selected { border-bottom-color: #000 !important; color: #000 !important; }
"""


# ========== 建库页面 ==========
def do_index(image_zip):
    """建库：可接收多张图片"""
    con = init_index_db()
    count = 0
    logs = []
    for f in os.listdir(HERE + "/demo_images"):
        path = HERE + "/demo_images/" + f
        if not f.lower().endswith((".jpg",".jpeg",".png")): continue
        try:
            tags = parse_tags(path)
            if tags:
                insert(con, path, tags)
                count += 1
                logs.append(f"✅ {f} → {tags.get('上衣类型','?')}/{tags.get('上衣颜色','?')}")
            else:
                logs.append(f"❌ {f} 分析失败")
        except Exception as e:
            logs.append(f"❌ {f} {e}")
        time.sleep(0.3)
    con.close()
    return "\n".join(logs) + f"\n\n📦 共入库 {count} 条记录"


# ========== 搜索页面 ==========
def do_search(query):
    if not query.strip():
        return "请输入搜索词", None
    rows, criteria = search_module.search(query)
    if not rows:
        return "<p style='color:#000'>无匹配结果</p>", None

    html = f"""<div style="margin-bottom:16px;border-bottom:1px solid #ccc;padding-bottom:8px">
        <span style="background:#000;color:#fff;padding:1px 8px;font-size:11px;letter-spacing:1px">QUERY</span>
        <span style="margin-left:8px;color:#000;font-size:14px">{query}</span>
    </div>"""

    for r in rows:
        img_b64 = r[1]
        src = f"data:image/jpeg;base64,{img_b64}"
        attrs = (
            f"{r[2] or '—'} &nbsp;|&nbsp; {r[4] or '—'} &nbsp;|&nbsp; {r[6] or '—'}"
            f" &nbsp;|&nbsp; {'◉' if r[7] else '○'}{' ◉' if r[8] else ' ○'}{' ◉' if r[9] else ' ○'}"
        )
        html += f"""
        <div style="display:inline-block;margin:6px;padding:0;width:200px;text-align:center;vertical-align:top;border:1px solid #ccc">
            <div style="width:200px;height:200px;overflow:hidden;background:#fff;display:flex;align-items:center;justify-content:center;border-bottom:1px solid #ccc">
                <img src="{src}" style="max-width:100%;max-height:100%;object-fit:contain">
            </div>
            <div style="font-size:12px;color:#000;padding:6px 4px;line-height:1.5">{attrs}</div>
            <div style="font-size:10px;color:#555;padding:0 4px 4px">{r[0]}</div>
        </div>"""

    html += f"<div style='clear:both;padding-top:8px;font-size:12px;color:#555'>{len(rows)} result(s)</div>"
    return html, html


# ========== 上传图片并打标入库 ==========
def upload_and_tag(file):
    if file is None:
        return None, "请选择图片"
    path = file.name if hasattr(file, 'name') else file
    try:
        tags = parse_tags(path)
        if not tags:
            return None, "❌ 分析失败"
        con = sqlite3.connect(DB_PATH)
        insert(con, path, tags)
        con.close()
        result = f"✅ 已入库\n\n"
        for k, v in tags.items():
            if isinstance(v, bool):
                v = "是" if v else "否"
            result += f"{k}: {v}\n"
        result += f"\n{os.path.basename(path)}"
        return path, result
    except Exception as e:
        return None, f"❌ 失败: {e}"


# ========== Gradio App ==========
with gr.Blocks(title="仅文搜图", css=CUSTOM_CSS, theme=gr.themes.Base()) as app:
    gr.Markdown("## 仅文搜图")

    with gr.Tabs():
        # ===== Tab 1: 文本搜索 =====
        with gr.Tab("搜索"):
            with gr.Row():
                with gr.Column(scale=2):
                    search_input = gr.Textbox(
                        label="", placeholder="白色上衣 / 红色连衣裙 / 短发 / 戴帽子",
                        lines=1, show_label=False
                    )
                    search_btn = gr.Button("搜索", variant="primary", size="sm")
                with gr.Column(scale=1):
                    gr.Markdown(
                        "<span style='font-size:12px;color:#000'>试试：</span>"
                        "<span style='font-size:12px;color:#000'>白色上衣 · 红色连衣裙 · 短发 · 戴帽子 · 灰色毛衣</span>"
                    )
            search_output = gr.HTML(label="")

        # ===== Tab 2: 上传新图入库 =====
        with gr.Tab("上传"):
            with gr.Row():
                with gr.Column():
                    upload = gr.Image(label="", type="filepath", height=280, show_label=False)
                    upload_btn = gr.Button("打标入库", variant="primary", size="sm")
                with gr.Column():
                    upload_preview = gr.Image(label="", height=280, show_label=False)
                    upload_result = gr.Textbox(label="", lines=10, show_label=False)

        # ===== Tab 3: 查看数据库 =====
        with gr.Tab("数据库"):
            refresh_btn = gr.Button("刷新", variant="primary", size="sm")
            db_display = gr.HTML()

    # ---------- 事件绑定 ----------
    search_btn.click(
        fn=do_search,
        inputs=search_input,
        outputs=[search_output, search_output]
    )
    search_input.submit(
        fn=do_search,
        inputs=search_input,
        outputs=[search_output, search_output]
    )

    upload_btn.click(
        fn=upload_and_tag,
        inputs=upload,
        outputs=[upload_preview, upload_result]
    )

    def show_db():
        if not os.path.exists(DB_PATH):
            return "<p style='color:#000'>暂无数据</p>"
        con = sqlite3.connect(DB_PATH)
        rows = con.execute("""
            SELECT image_path, coat_type, pants_type, coat_color, pants_color,
                   hairstyle, has_glasses, has_hat, has_mask, action
            FROM persons
        """).fetchall()
        con.close()
        if not rows:
            return "<p style='color:#000'>数据库为空</p>"
        html = """
        <table style="width:100%;border-collapse:collapse;font-size:13px">
        <tr style="border-bottom:1px solid #ccc;color:#000">
            <th style="padding:6px;text-align:left;font-weight:500">图片</th>
            <th style="padding:6px;font-weight:500">上衣</th>
            <th style="padding:6px;font-weight:500">下装</th>
            <th style="padding:6px;font-weight:500">上衣色</th>
            <th style="padding:6px;font-weight:500">下装色</th>
            <th style="padding:6px;font-weight:500">发型</th>
            <th style="padding:6px;font-weight:500">眼镜</th>
            <th style="padding:6px;font-weight:500">帽子</th>
            <th style="padding:6px;font-weight:500">口罩</th>
            <th style="padding:6px;font-weight:500">动作</th>
        </tr>
        """
        for r in rows:
            html += f"""<tr style="border-bottom:1px solid #ddd">
                <td style="padding:6px;color:#000">{r[0]}</td>
                <td style="padding:6px;text-align:center;color:#000">{r[1] or '-'}</td>
                <td style="padding:6px;text-align:center;color:#000">{r[2] or '-'}</td>
                <td style="padding:6px;text-align:center;color:#000">{r[3] or '-'}</td>
                <td style="padding:6px;text-align:center;color:#000">{r[4] or '-'}</td>
                <td style="padding:6px;text-align:center;color:#000">{r[5] or '-'}</td>
                <td style="padding:6px;text-align:center">{'是' if r[6] else '否'}</td>
                <td style="padding:6px;text-align:center">{'是' if r[7] else '否'}</td>
                <td style="padding:6px;text-align:center">{'是' if r[8] else '否'}</td>
                <td style="padding:6px;text-align:center;color:#000">{r[9] or '-'}</td>
            </tr>"""
        html += "</table>"
        return html

    refresh_btn.click(fn=show_db, outputs=db_display)
    app.load(fn=show_db, outputs=db_display)


if __name__ == "__main__":
    app.launch(server_name="0.0.0.0", server_port=7862, share=False)
