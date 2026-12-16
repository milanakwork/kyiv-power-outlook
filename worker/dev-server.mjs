// Локальний запуск посередника для перевірки: node worker/dev-server.mjs  →  http://localhost:8787
import http from "node:http";
import worker from "./address-proxy.js";

http.createServer(async (req, res) => {
  const r = await worker.fetch(new Request(`http://localhost:8787${req.url}`, { method: req.method, headers: req.headers }));
  res.writeHead(r.status, Object.fromEntries(r.headers));
  res.end(Buffer.from(await r.arrayBuffer()));
}).listen(8787, () => console.log("посередник: http://localhost:8787"));
