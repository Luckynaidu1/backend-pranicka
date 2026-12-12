import fs from 'node:fs';
import path from 'node:path';

import makeWASocket, {
  Browsers,
  DisconnectReason,
  fetchLatestBaileysVersion,
  useMultiFileAuthState,
} from '@whiskeysockets/baileys';
import QRCode from 'qrcode';

import { normalizeWhatsAppRecipient } from './phone.mjs';

const baileysLogger = {
  level: 'silent',
  child: () => baileysLogger,
  trace: () => undefined,
  debug: () => undefined,
  info: () => undefined,
  warn: () => undefined,
  error: () => undefined,
  fatal: () => undefined,
};

/** @type {string} */
let baseAuthRoot = '';

export function sanitizeBaileysSessionId(raw) {
  const s = String(raw || 'default').trim();
  if (!s) return 'default';
  return s.replace(/[^a-zA-Z0-9._-]/g, '_').slice(0, 120);
}

function ensureAuthDir(dir) {
  fs.mkdirSync(dir, { recursive: true });
}

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function disconnectMessage(lastDisconnect) {
  const err = lastDisconnect?.error;
  const statusCode = err?.output?.statusCode;
  const text = err?.message || err?.output?.payload?.message;
  if (text && statusCode) return `${text} (${statusCode})`;
  if (text) return text;
  if (statusCode) return `WhatsApp disconnected (${statusCode})`;
  return undefined;
}

async function renderQrDataUrl(qr) {
  if (!qr) return undefined;
  return QRCode.toDataURL(qr, { margin: 1, width: 280 });
}

class BaileysSession {
  /** @param {string} sessionId @param {string} authDir */
  constructor(sessionId, authDir) {
    this.sessionId = sessionId;
    this.authDirResolved = path.resolve(authDir);
    /** @type {import('@whiskeysockets/baileys').WASocket | null} */
    this.socket = null;
    /** @type {'idle' | 'qr' | 'connecting' | 'open' | 'closed'} */
    this.phase = 'idle';
    /** @type {string | null} */
    this.latestQrRaw = null;
    /** @type {string | null} */
    this.linkedPhone = null;
    /** @type {Promise<void> | null} */
    this.starting = null;
    this.linkingPaused = false;
    /** @type {string | null} */
    this.lastError = null;
  }

  clearAuthDir() {
    ensureAuthDir(this.authDirResolved);
    for (const name of fs.readdirSync(this.authDirResolved)) {
      try {
        fs.unlinkSync(path.join(this.authDirResolved, name));
      } catch {
        /* ignore */
      }
    }
  }

  async stopSocket() {
    const sock = this.socket;
    this.socket = null;
    if (!sock) return;
    try {
      sock.ev.removeAllListeners('connection.update');
      sock.ev.removeAllListeners('creds.update');
      await sock.end(undefined);
    } catch {
      /* ignore */
    }
  }

  async connect() {
    await this.stopSocket();
    ensureAuthDir(this.authDirResolved);

    const { state, saveCreds } = await useMultiFileAuthState(this.authDirResolved);
    let version;
    try {
      ({ version } = await fetchLatestBaileysVersion());
    } catch (err) {
      this.lastError = err instanceof Error ? err.message : 'Could not fetch WhatsApp version';
      this.phase = 'closed';
      throw err;
    }

    this.phase = 'connecting';
    this.latestQrRaw = null;
    this.lastError = null;

    const sock = makeWASocket({
      version,
      auth: state,
      logger: baileysLogger,
      browser: Browsers.macOS('Desktop'),
      syncFullHistory: false,
      generateHighQualityLinkPreview: true,
      getMessage: async () => undefined,
    });

    this.socket = sock;
    const self = this;

    sock.ev.on('creds.update', saveCreds);

    sock.ev.on('connection.update', async (update) => {
      const { connection, lastDisconnect, qr, isNewLogin } = update;

      if (qr) {
        self.phase = 'qr';
        self.latestQrRaw = qr;
        self.lastError = null;
      }

      if (connection === 'open') {
        self.phase = 'open';
        self.latestQrRaw = null;
        self.lastError = null;
        const me = sock.user?.id?.split(':')[0] ?? sock.user?.id?.split('@')[0];
        self.linkedPhone = me ?? null;
        if (isNewLogin) {
          console.info('[whatsapp-bridge] linked', self.sessionId, self.linkedPhone);
        }
      }

      if (connection === 'close') {
        const msg = disconnectMessage(lastDisconnect);
        self.lastError = msg ?? 'Connection closed';
        self.phase = 'closed';
        const statusCode = lastDisconnect?.error?.output?.statusCode;
        const shouldReconnect = statusCode !== DisconnectReason.loggedOut;
        console.warn('[whatsapp-bridge] close', self.sessionId, self.lastError);
        self.socket = null;
        if (shouldReconnect) {
          setTimeout(() => {
            void self.start();
          }, 2500);
        } else {
          self.linkedPhone = null;
          self.phase = 'idle';
          self.latestQrRaw = null;
          self.clearAuthDir();
          setTimeout(() => {
            void self.start();
          }, 600);
        }
      }
    });
  }

  start() {
    if (this.starting) return this.starting;
    this.starting = this.connect().finally(() => {
      this.starting = null;
    });
    return this.starting;
  }

  async getStatus() {
    if (
      !this.linkingPaused &&
      !this.socket &&
      !this.starting &&
      this.phase === 'idle' &&
      !this.linkedPhone
    ) {
      void this.start();
    }
    const qrDataUrl = this.linkingPaused ? undefined : await renderQrDataUrl(this.latestQrRaw);
    const message =
      this.lastError && !this.linkedPhone && !qrDataUrl ? this.lastError : undefined;
    return {
      session: this.sessionId,
      provider: 'baileys',
      connected: this.phase === 'open',
      needsQr:
        !this.linkingPaused &&
        (this.phase === 'qr' ||
          this.phase === 'connecting' ||
          (this.phase === 'idle' && !this.linkedPhone)),
      phase: this.phase,
      paused: this.linkingPaused,
      qrDataUrl,
      linkedPhone: this.linkingPaused ? null : this.linkedPhone,
      message,
    };
  }

  async logout() {
    this.linkingPaused = true;
    this.starting = null;
    try {
      await this.socket?.logout();
    } catch {
      /* ignore */
    }
    await this.stopSocket();
    this.phase = 'idle';
    this.latestQrRaw = null;
    this.linkedPhone = null;
    this.lastError = null;
    this.clearAuthDir();
    return this.getStatus();
  }

  async restart() {
    this.linkingPaused = false;
    this.starting = null;
    this.lastError = null;
    await this.stopSocket();
    this.phase = 'idle';
    this.latestQrRaw = null;
    this.linkedPhone = null;
    this.clearAuthDir();
    await this.start();

    const deadline = Date.now() + 60_000;
    while (Date.now() < deadline) {
      if (this.latestQrRaw || this.phase === 'open') {
        return this.getStatus();
      }
      if (this.phase === 'closed' && this.lastError && !this.starting) {
        await delay(800);
        void this.start();
      }
      await delay(400);
    }
    return this.getStatus();
  }

  async sendMessage(to, content) {
    if (!this.socket || this.phase !== 'open') {
      throw new Error('WhatsApp (Baileys) is not connected. Scan the QR in hotel settings first.');
    }
    const recipient = normalizeWhatsAppRecipient(to);
    if (!recipient) throw new Error('Invalid WhatsApp number');

    const jid = `${recipient}@s.whatsapp.net`;
    const result = await this.socket.sendMessage(jid, content);
    return { messageId: result?.key?.id ?? undefined };
  }
}

/** @type {Map<string, BaileysSession>} */
const sessions = new Map();

export function initBaileysBridge(authRoot) {
  baseAuthRoot = path.resolve(authRoot);
  ensureAuthDir(baseAuthRoot);
}

function sessionAuthDir(sessionId) {
  return path.join(baseAuthRoot, sessionId);
}

function getSession(sessionIdRaw) {
  const sessionId = sanitizeBaileysSessionId(sessionIdRaw);
  let row = sessions.get(sessionId);
  if (!row) {
    row = new BaileysSession(sessionId, sessionAuthDir(sessionId));
    sessions.set(sessionId, row);
  }
  return row;
}

/** @deprecated use getBaileysStatus(sessionId) */
export function startBaileys(authDir) {
  initBaileysBridge(authDir);
  return Promise.resolve();
}

export async function getBaileysStatus(sessionId = 'default') {
  return getSession(sessionId).getStatus();
}

export async function logoutBaileys(sessionId = 'default') {
  return getSession(sessionId).logout();
}

export async function restartBaileys(sessionId = 'default') {
  return getSession(sessionId).restart();
}

export async function sendBaileysText(sessionId, to, message) {
  return getSession(sessionId).sendMessage(to, { text: message });
}

export async function sendBaileysImage(sessionId, to, image) {
  return getSession(sessionId).sendMessage(to, { image, mimetype: 'image/png' });
}
