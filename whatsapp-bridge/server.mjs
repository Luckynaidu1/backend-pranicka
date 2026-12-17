import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  getBaileysStatus,
  initBaileysBridge,
  logoutBaileys,
  restartBaileys,
  sendBaileysImage,
  sendBaileysText,
} from './baileys-service.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const authDir =
  process.env.WHATSAPP_BAILEYS_AUTH_DIR || path.join(__dirname, '..', '.whatsapp-auth');
const port = Number(process.env.WHATSAPP_BRIDGE_PORT || 8787);

initBaileysBridge(authDir);

function json(res, code, body) {
  res.writeHead(code, { 'Content-Type': 'application/json' });
  res.end(JSON.stringify(body));
}

async function readJson(req) {
  const chunks = [];
  for await (const chunk of req) chunks.push(chunk);
  if (!chunks.length) return {};
  return JSON.parse(Buffer.concat(chunks).toString('utf8'));
}

function sessionFromRequest(url, body) {
  const fromQuery = url.searchParams.get('session');
  if (fromQuery?.trim()) return fromQuery.trim();
  if (body?.session?.trim()) return body.session.trim();
  return 'default';
}

async function readPng(req) {
  const chunks = [];
  let size = 0;
  for await (const chunk of req) {
    size += chunk.length;
    if (size > 5_000_000) throw new Error('Bill image exceeds 5 MB');
    chunks.push(chunk);
  }
  const image = Buffer.concat(chunks, size);
  const pngSignature = Buffer.from('89504e470d0a1a0a', 'hex');
  if (!image.subarray(0, pngSignature.length).equals(pngSignature)) throw new Error('Expected a PNG bill image');
  return image;
}

const server = http.createServer(async (req, res) => {
  try {
    const url = new URL(req.url || '/', `http://127.0.0.1:${port}`);
    if (req.method === 'GET' && url.pathname === '/health') {
      return json(res, 200, { ok: true });
    }
    if (req.method === 'GET' && url.pathname === '/status') {
      const session = sessionFromRequest(url, null);
      return json(res, 200, await getBaileysStatus(session));
    }
    if (req.method === 'POST' && url.pathname === '/relink') {
      const body = await readJson(req);
      const session = sessionFromRequest(url, body);
      const status = await restartBaileys(session);
      return json(res, 200, status);
    }
    if (req.method === 'POST' && url.pathname === '/logout') {
      const body = await readJson(req);
      const session = sessionFromRequest(url, body);
      const status = await logoutBaileys(session);
      return json(res, 200, status);
    }
    if (req.method === 'POST' && url.pathname === '/send') {
      const body = await readJson(req);
      const session = sessionFromRequest(url, body);
      const result = await sendBaileysText(session, body.to, body.message);
      return json(res, 200, { sent: true, ...result, mode: 'baileys', session });
    }
    if (req.method === 'POST' && url.pathname === '/send-image') {
      const session = sessionFromRequest(url, null);
      const to = req.headers['x-whatsapp-recipient'];
      if (typeof to !== 'string' || !/^\+?[1-9]\d{7,14}$/.test(to)) {
        return json(res, 400, { error: 'Invalid WhatsApp number' });
      }
      const image = await readPng(req);
      const result = await sendBaileysImage(session, to, image);
      if (!result.messageId) throw new Error('WhatsApp did not accept the image');
      return json(res, 200, { sent: true, ...result, mode: 'baileys' });
    }
    json(res, 404, { error: 'not_found' });
  } catch (err) {
    const message = err instanceof Error ? err.message : 'Bridge error';
    json(res, 400, { error: message });
  }
});

server.listen(port, '127.0.0.1', () => {
  console.info(
    `[whatsapp-bridge] listening on http://127.0.0.1:${port} authRoot=${path.resolve(authDir)} (per-branch sessions)`,
  );
});
