import re
from urllib.parse import urlparse

import requests
import yt_dlp
from flask import Flask, Response, abort, jsonify, render_template_string, request

app = Flask(__name__)

PIN = re.compile(r"^https?://([\w-]+\.)*(pinterest\.[a-z.]+|pin\.it)/\S+$", re.I)
UA = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120 Mobile Safari/537.36"
}


def host_ok(u):
    h = urlparse(u).hostname or ""
    return h.endswith("pinimg.com") and urlparse(u).scheme in ("http", "https")


def via_ytdlp(link):
    opts = {
        "quiet": True,
        "skip_download": True,
        "format": "best[protocol^=http][ext=mp4]/best[protocol^=http]",
    }
    with yt_dlp.YoutubeDL(opts) as y:
        i = y.extract_info(link, download=False)
    if not host_ok(i["url"]):
        raise ValueError("url inesperada")
    return {
        "kind": "video",
        "title": i.get("title") or "pinterest",
        "thumb": i.get("thumbnail"),
        "url": i["url"],
    }


def via_html(link):
    html = requests.get(link, headers=UA, timeout=15).text

    def og(p):
        m = re.search(
            r'<meta[^>]+property=["\']%s["\'][^>]+content=["\']([^"\']+)' % p, html
        )
        return m.group(1).replace("&amp;", "&") if m else None

    title = og("og:title") or "pinterest"
    video, img = og("og:video"), og("og:image")
    if video and host_ok(video):
        return {"kind": "video", "title": title, "thumb": img, "url": video}
    if img and host_ok(img):
        big = re.sub(r"pinimg\.com/[^/]+/", "pinimg.com/originals/", img)
        try:
            ok = requests.head(big, headers=UA, timeout=8).status_code == 200
        except Exception:
            ok = False
        return {"kind": "image", "title": title, "thumb": img, "url": big if ok else img}
    raise ValueError("nada encontrado")


@app.post("/api/info")
def info():
    link = ((request.get_json(silent=True) or {}).get("url") or "").strip()
    if not PIN.match(link):
        return jsonify(error="Cole um link válido do Pinterest."), 400
    for fn in (via_ytdlp, via_html):
        try:
            return jsonify(fn(link))
        except Exception:
            continue
    return jsonify(error="Não consegui baixar esse pin. Tente outro link."), 422


@app.get("/dl")
def dl():
    u = request.args.get("u", "")
    if not host_ok(u):
        abort(400)
    r = requests.get(u, headers=UA, stream=True, timeout=20)
    name = re.sub(r"[^\w.-]+", "_", request.args.get("name", "pinterest"))[:60]
    ext = u.split("?")[0].rsplit(".", 1)[-1][:4]
    h = {
        "Content-Disposition": f'attachment; filename="{name}.{ext}"',
        "Content-Type": r.headers.get("Content-Type", "application/octet-stream"),
    }
    if r.headers.get("Content-Length"):
        h["Content-Length"] = r.headers["Content-Length"]
    return Response(r.iter_content(65536), headers=h)


PAGE = """<!doctype html>
<html lang="pt-BR"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Baixar do Pinterest</title>
<style>
*{box-sizing:border-box}
body{margin:0;font-family:system-ui,sans-serif;background:#111;color:#f2f2f2;
min-height:100vh;display:flex;justify-content:center;padding:24px 16px}
main{width:100%;max-width:440px}
h1{font-size:26px;margin:8px 0 4px}
p.sub{color:#aaa;margin:0 0 20px}
input{width:100%;padding:14px;border-radius:12px;border:1px solid #333;
background:#1b1b1b;color:#fff;font-size:16px}
button,a.btn{display:block;width:100%;margin-top:10px;padding:14px;border:0;
border-radius:12px;background:#e60023;color:#fff;font-size:16px;font-weight:600;
text-align:center;text-decoration:none;cursor:pointer}
button.ghost{background:#2a2a2a}
#res{margin-top:20px}
#res img{width:100%;border-radius:12px;max-height:60vh;object-fit:contain;background:#000}
#msg{color:#ff8a8a;margin-top:12px}
footer{color:#777;font-size:12px;margin-top:28px;text-align:center}
</style></head><body><main>
<h1>📌 Baixar do Pinterest</h1>
<p class="sub">Cole o link do pin. Vídeo ou imagem, grátis.</p>
<input id="u" placeholder="https://pin.it/..." inputmode="url" autocomplete="off">
<button class="ghost" id="paste">Colar link</button>
<button id="go">Baixar</button>
<div id="msg"></div>
<div id="res"></div>
<footer>Use apenas para referência pessoal. Respeite os direitos dos criadores.</footer>
</main>
<script>
const $=id=>document.getElementById(id);
$("paste").onclick=async()=>{try{$("u").value=await navigator.clipboard.readText()}catch(e){$("msg").textContent="Cole manualmente no campo."}};
$("go").onclick=async()=>{
  $("msg").textContent="";$("res").innerHTML="";
  const btn=$("go");btn.disabled=true;btn.textContent="Buscando...";
  try{
    const r=await fetch("/api/info",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({url:$("u").value})});
    const d=await r.json();
    if(!r.ok){$("msg").textContent=d.error;return}
    const dl="/dl?u="+encodeURIComponent(d.url)+"&name="+encodeURIComponent(d.title);
    const media=d.kind==="video"?'<video src="'+dl.replace("/dl","/dl")+'" poster="'+(d.thumb||"")+'" controls playsinline style="width:100%;border-radius:12px;max-height:60vh"></video>':'<img src="'+(d.thumb||d.url)+'">';
    $("res").innerHTML=media+'<a class="btn" href="'+dl+'">Salvar '+(d.kind==="video"?"vídeo":"imagem")+'</a>';
  }catch(e){$("msg").textContent="Erro de conexão. Tente de novo."}
  finally{btn.disabled=false;btn.textContent="Baixar"}
};
</script></body></html>"""


@app.get("/")
def home():
    return render_template_string(PAGE)
