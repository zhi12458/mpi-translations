import base64
import html
import json
import os
import zipfile
from pathlib import Path

d = Path(os.environ["D"])
qa = d / "test/online-qa/公開練習"
gallery = d / "實錄版/譯稿範例.html"
src = """<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>MPI · 譯稿範例</title>
<style>
body{font:18px/1.6 'PingFang TC','Microsoft JhengHei',sans-serif;margin:0;background:#f5f3ed;color:#163e39}
main{max-width:1100px;margin:0 auto;padding:28px 44px}header,nav{display:flex;align-items:center;gap:10px;flex-wrap:wrap}header{justify-content:space-between;border-bottom:1px solid #bdccc6;padding-bottom:16px}
strong{letter-spacing:.07em;font-size:23px}small{color:#526b65}nav{padding:22px 0}button{background:white;border:1px solid #b7cdc7;color:#15443d;font:inherit;font-weight:500;cursor:pointer;border-radius:7px;padding:8px 17px}
button[aria-pressed=true]{background:#16594e;color:white;border-color:#16594e}button:hover{box-shadow:0 0 0 3px #edac70}article{background:white;border-radius:10px;overflow:auto;max-height:60vh;box-shadow:0 3px 14px #1232}img{display:block;width:100%}
section{padding:24px 32px}h2{font-size:19px;color:#976138}b{font-size:24px}p{font-size:17px}footer{margin-top:18px;color:#506763;font-size:16px}
@media(max-width:650px){main{padding:16px}button{font-size:15px;padding:5px 8px}article img{min-width:590px}}
</style><main><header><strong>MPI　 /　 譯稿範例</strong><small>正念練習　 ·　 公開格式樣本</small></header><nav>"""
names = [
    "文章英文",
    "文章對照",
    "輔材英文",
    "輔材對照",
    "簡報英文",
    "簡報對照",
    "XMind",
]
for i, n in enumerate(names):
    src += f'<button onclick="pick({i})">{n}</button>'
src += "</nav>"
for i, k in enumerate([4, 3, 6, 5, 2, 1]):
    data = base64.b64encode((d / f"實錄素材/{k}.png").read_bytes()).decode()
    src += f'<article hidden><img alt="{names[i]}預覽" src="data:image/png;base64,{data}"></article>'
src += "<article hidden><section>"
for path, label in [
    (qa / "正念導圖.xmind", "中文原稿"),
    (next(qa.glob("MPI-譯稿/*/output/*.xmind")), "英文版.xmind"),
]:
    node = json.loads(zipfile.ZipFile(path).read("content.json"))[0]["rootTopic"]
    src += f"<h2>{label}　 /　 節點文字</h2><b>{html.escape(node['title'])}</b><p>└　{html.escape(node['children']['attached'][0]['title'])}</p>"
src += """</section></article><footer>Word 與簡報顯示文件預覽，心智圖顯示節點摘錄。此處使用預先配對的中英文，僅供查看格式。</footer></main>
<script>function pick(i){document.querySelectorAll('article').forEach((a,k)=>{a.hidden=i!==k;a.scrollTop=0});document.querySelectorAll('button').forEach((b,k)=>b.setAttribute('aria-pressed',i===k))}pick(/^[0-6]$/.test(location.hash.slice(1))?Number(location.hash.slice(1)):0)</script></html>"""
gallery.write_text(src)
