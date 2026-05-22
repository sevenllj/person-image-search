"""
批量下载 210 张 picsum 图片（混含人物+风景+物品）
然后直接批量打标入库，非人物图自然无匹配
"""
import requests, os, time, random

HERE = os.path.dirname(os.path.abspath(__file__))
IMGDIR = os.path.join(HERE, "demo_images")
os.makedirs(IMGDIR, exist_ok=True)

target = 210
existing = {f for f in os.listdir(IMGDIR) if f.endswith(".jpg") and not f.startswith("_")}
count = len(existing)
print(f"已有 {count} 张，目标 {target}")

# 用种子范围下载
seeds = list(range(1, 200000))
random.shuffle(seeds)

for seed in seeds:
    if count >= target:
        break
    fname = f"{seed}.jpg"
    fpath = os.path.join(IMGDIR, fname)
    if fname in existing:
        continue
    try:
        r = requests.get(f"https://picsum.photos/seed/{seed}/400/500",
                        timeout=20, allow_redirects=True)
        if r.status_code == 200 and len(r.content) >= 5000:
            with open(fpath, "wb") as f:
                f.write(r.content)
            count += 1
            if count % 20 == 0:
                print(f"[{count}/{target}] ...")
    except:
        pass
    time.sleep(0.03)

print(f"\n✅ 下载完成！共 {count} 张图片")
ls_d = os.listdir(IMGDIR)
jpg = [f for f in ls_d if f.endswith(".jpg") and not f.startswith("_")]
print(f"demo_images/ 目录下 {len(jpg)} 张图片")
