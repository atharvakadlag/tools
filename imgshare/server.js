#!/usr/bin/env node
// imgshare: open the printed URL on your phone, pick/take photos,
// each upload lands on this Mac's clipboard. Zero dependencies.
const http = require("http");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { execFile } = require("child_process");

const PORT = +process.env.PORT || 8799;
const DIR = path.join(os.tmpdir(), "imgshare");
fs.mkdirSync(DIR, { recursive: true });

const PAGE = `<!doctype html><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>imgshare</title>
<style>
body{font:16px system-ui;margin:0;padding:24px;background:#111;color:#eee;text-align:center}
label{display:block;padding:48px 16px;border:2px dashed #555;border-radius:16px;font-size:20px}
input{display:none}#log{margin-top:20px;text-align:left}
.ok{color:#6c6}.err{color:#f66}
</style>
<label>📷 Take photo<input id=c type=file accept="image/*" capture="environment"></label>
<label style="margin-top:16px">🖼 Choose from library<input id=f type=file accept="image/*" multiple></label>
<div id=log></div>
<script>
const log=document.getElementById("log");
async function send(inp){
  for(const file of inp.files){
    const p=document.createElement("div");p.textContent="Sending "+file.name+"…";log.prepend(p);
    try{
      const r=await fetch("/upload",{method:"POST",headers:{"Content-Type":file.type||"application/octet-stream"},body:file});
      if(!r.ok)throw new Error(await r.text());
      p.textContent="✓ "+file.name+" copied to Mac clipboard";p.className="ok";
    }catch(e){p.textContent="✗ "+file.name+": "+e.message;p.className="err"}
  }
  inp.value="";
}
f.onchange=()=>send(f);c.onchange=()=>send(c);
</script>`;

function toClipboard(file, cb) {
  // Normalise anything (HEIC, WebP, ...) to PNG, then put it on the clipboard.
  const png = file + ".png";
  execFile("sips", ["-s", "format", "png", file, "--out", png], (err) => {
    if (err) return cb(err);
    const script = `set the clipboard to (read (POSIX file "${png}") as «class PNGf»)`;
    execFile("osascript", ["-e", script], (err2) => {
      fs.unlink(file, () => {});
      fs.unlink(png, () => {});
      cb(err2);
    });
  });
}

http
  .createServer((req, res) => {
    if (req.method === "GET") {
      res.writeHead(200, { "Content-Type": "text/html" });
      return res.end(PAGE);
    }
    if (req.method === "POST" && req.url === "/upload") {
      const file = path.join(DIR, Date.now() + "-" + Math.random().toString(36).slice(2));
      const out = fs.createWriteStream(file);
      let size = 0;
      req.on("data", (c) => {
        size += c.length;
        if (size > 50e6) req.destroy();
      });
      req.pipe(out);
      out.on("finish", () =>
        toClipboard(file, (err) => {
          if (err) {
            res.writeHead(500);
            return res.end("could not copy: " + err.message);
          }
          console.log(new Date().toLocaleTimeString(), "copied", size, "bytes");
          res.writeHead(200);
          res.end("ok");
        })
      );
      return;
    }
    res.writeHead(404);
    res.end();
  })
  .listen(PORT, "0.0.0.0", () => {
    console.log("imgshare running. Open on your phone (same Wi-Fi):");
    for (const addrs of Object.values(os.networkInterfaces()))
      for (const a of addrs)
        if (a.family === "IPv4" && !a.internal) console.log(`  http://${a.address}:${PORT}`);
  });
