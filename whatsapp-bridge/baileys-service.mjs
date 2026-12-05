import fs from 'node:fs';
import path from 'node:path';

import makeWASocket, {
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
    const { version } = await fetchLatestBaileysVersion();

    this.phase = 'connecting';
    this.latestQrRaw = null;

    const sock = makeWASocket({
      version,
      auth: state,
      printQRInTerminal: false,
      logger: baileysLogger,
      browser: ['Pranicka', 'Hotel', `B-${this.sessionId.slice(0, 24)}`],
      syncFullHistory: false,
      generateHighQualityLinkPreview: true,
    });

    this.socket = sock;
    const self = this;

    sock.ev.on('creds.update', saveCreds);

    sock.ev.on('connection.update', async (update) => {
      const { connection, lastDisconnect, qr, isNewLogin } = update;

      if (qr) {
        self.phase = 'qr';
        self.latestQrRaw = qr;
      }

      if (connection === 'open') {
        self.phase = 'open';
        self.latestQrRaw = null;
        const me = sock.user?.id?.split(':')[0] ?? sock.user?.id?.split('@')[0];
        self.linkedPhone = me ?? null;
        if (isNewLogin) {
          console.info('[whatsapp-bridge] linked', self.sessionId, self.linkedPhone);
        }
      }

      if (connection === 'close') {
        self.phase = 'closed';
        const statusCode = lastDisconnect?.error?.output?.statusCode;
        const shouldReconnect = statusCode !== DisconnectReason.loggedOut;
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
      qrDataUrl: this.linkingPaused ? undefined : await renderQrDataUrl(this.latestQrRaw),
      linkedPhone: this.linkingPaused ? null : this.linkedPhone,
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
    this.clearAuthDir();
    return this.getStatus();
  }

  async restart() {
    this.linkingPaused = false;
    this.starting = null;
    await this.stopSocket();
    this.phase = 'idle';
    this.latestQrRaw = null;
    this.linkedPhone = null;
    this.clearAuthDir();
    await this.start();

    const deadline = Date.now() + 30_000;
    while (Date.now() < deadline) {
      if (this.latestQrRaw || this.phase === 'open') {
        return this.getStatus();
      }
      await delay(400);
    }
    return this.getStatus();
  }

  async sendText(to, message) {
    if (!this.socket || this.phase !== 'open') {
      throw new Error('WhatsApp (Baileys) is not connected. Scan the QR in hotel settings first.');
    }
    const recipient = normalizeWhatsAppRecipient(to);
    if (!recipient) throw new Error('Invalid WhatsApp number');

    const jid = `${recipient}@s.whatsapp.net`;
    const result = await this.socket.sendMessage(jid, { text: message });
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
  return getSession(sessionId).sendText(to, message);
}