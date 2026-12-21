/**
 * Pure-browser WebMIDI + File System Access API engine for EP-133 K.O. II.
 * Enables running directly on GitHub Pages (HTTPS) with zero installation.
 * Falls back cleanly when running against the local Python server (panel_server.py).
 */
(function (global) {
  'use strict';

  const TE_MFR = [0x00, 0x20, 0x76];
  const EP133_PRODUCT = 0x33;
  const EP40_PRODUCT = 0x3C;
  const CMD_FILE = 0x05;
  const DEBUG_MARKER = 0x33;
  const SOUNDS_NODE_ID = 1000;
  const PROJECTS_NODE_ID = 2000;
  const SOUND_CREATE_FLAGS = 0x05;
  const PROJECT_CREATE_FLAGS = 0x06;
  const GET_PAGE_BYTES = 324;

  const GROUP_DEFS = [
    ['RECORDINGS', 'Recordings', '#ff4f00'],
    ['KICK', 'Kick', '#ef4444'],
    ['SNARE', 'Snare', '#f59e0b'],
    ['CYMB', 'Cymb', '#eab308'],
    ['PERC', 'Perc', '#22c55e'],
    ['BASS', 'Bass', '#06b6d4'],
    ['MELOD', 'Melod', '#3b82f6'],
    ['LOOP', 'Loop', '#8b5cf6'],
    ['USER', 'User 1-2', '#ec4899'],
    ['SFX', 'SFX', '#94a3b8'],
  ];

  const CATEGORIES = [
    [1, 99, 'KICK', '001-099_KICK'],
    [100, 199, 'SNARE', '100-199_SNARE'],
    [200, 299, 'CYMB', '200-299_CYMB'],
    [300, 399, 'PERC', '300-399_PERC'],
    [400, 499, 'BASS', '400-499_BASS'],
    [500, 599, 'MELOD', '500-599_MELOD'],
    [600, 699, 'LOOP', '600-699_LOOP'],
    [700, 799, 'USER', '700-799_USER_1'],
    [800, 899, 'USER', '800-899_USER_2'],
    [900, 999, 'SFX', '900-999_SFX'],
  ];

  const GROUP_RANGES = {
    KICK: [1, 99], SNARE: [100, 199], CYMB: [200, 299], PERC: [300, 399],
    BASS: [400, 499], MELOD: [500, 599], LOOP: [600, 699], USER: [700, 899],
    SFX: [900, 999], RECORDINGS: [700, 899],
  };

  function sleep(ms) {
    return new Promise((r) => setTimeout(r, ms));
  }

  function pack7(raw) {
    const out = [];
    for (let i = 0; i < raw.length; i += 7) {
      let flags = 0;
      const lows = [];
      const end = Math.min(raw.length, i + 7);
      for (let b = 0; b < end - i; b++) {
        const v = raw[i + b];
        if (v & 0x80) flags |= (1 << b);
        lows.push(v & 0x7F);
      }
      out.push(flags, ...lows);
    }
    return out;
  }

  function unpack7(encoded) {
    const raw = [];
    let idx = 0;
    while (idx < encoded.length) {
      const flags = encoded[idx++];
      for (let b = 0; b < 7 && idx < encoded.length; b++) {
        let v = encoded[idx++];
        if (flags & (1 << b)) v |= 0x80;
        raw.push(v);
      }
    }
    return new Uint8Array(raw);
  }

  function classifySample(s) {
    const name = s.name || '';
    const sr = s.samplerate || 0;
    if (name.endsWith('.pcm') || sr === 46875) return 'RECORDINGS';
    const slot = Number(s.slot || 0);
    for (const [lo, hi, grp] of CATEGORIES) {
      if (slot >= lo && slot <= hi) return grp;
    }
    return 'SFX';
  }

  function categoryFolder(slot) {
    for (const [lo, hi, _grp, folder] of CATEGORIES) {
      if (slot >= lo && slot <= hi) return folder;
    }
    return 'other';
  }

  function safeName(name) {
    const base = String(name || 'sample')
      .replace(/\.(pcm|wav|aif|aiff)$/i, '')
      .replace(/[^A-Za-z0-9._-]+/g, '_')
      .replace(/^_+|_+$/g, '');
    return base || 'sample';
  }

  function pcmToWav(pcmBytes, sampleRate, channels) {
    const dataLen = pcmBytes.length;
    const buf = new ArrayBuffer(44 + dataLen);
    const view = new DataView(buf);
    const writeStr = (off, str) => { for (let i = 0; i < str.length; i++) view.setUint8(off + i, str.charCodeAt(i)); };
    writeStr(0, 'RIFF');
    view.setUint32(4, 36 + dataLen, true);
    writeStr(8, 'WAVE');
    writeStr(12, 'fmt ');
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true); // PCM
    view.setUint16(22, channels, true);
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * channels * 2, true);
    view.setUint16(32, channels * 2, true);
    view.setUint16(34, 16, true);
    writeStr(36, 'data');
    view.setUint32(40, dataLen, true);
    new Uint8Array(buf, 44).set(pcmBytes);
    return new Uint8Array(buf);
  }

  function parseWav(wavBytes) {
    const view = new DataView(wavBytes.buffer, wavBytes.byteOffset, wavBytes.byteLength);
    let sampleRate = 46875;
    let channels = 1;
    let offset = 12;
    let pcm = null;
    while (offset + 8 <= wavBytes.length) {
      const id = String.fromCharCode(
        wavBytes[offset], wavBytes[offset + 1], wavBytes[offset + 2], wavBytes[offset + 3]
      );
      const size = view.getUint32(offset + 4, true);
      if (id === 'fmt ' && offset + 8 + 16 <= wavBytes.length) {
        channels = view.getUint16(offset + 10, true) || 1;
        sampleRate = view.getUint32(offset + 12, true) || 46875;
      } else if (id === 'data') {
        pcm = wavBytes.slice(offset + 8, Math.min(wavBytes.length, offset + 8 + size));
        break;
      }
      offset += 8 + size + (size % 2);
    }
    if (!pcm) throw new Error('Invalid WAV file (missing data chunk)');
    return { pcm, sampleRate, channels };
  }

  function parseProjectTar(tarBytes) {
    const padToSlot = {};
    const triggeredPads = new Set();
    const patterns = [];
    let totalEvents = 0;
    const dec = new TextDecoder();
    let offset = 0;

    while (offset + 512 <= tarBytes.length) {
      const hdr = tarBytes.subarray(offset, offset + 512);
      if (hdr.every((b) => b === 0)) break;
      const nameEnd = hdr.indexOf(0);
      const name = dec.decode(hdr.subarray(0, nameEnd === -1 ? 100 : Math.min(100, nameEnd))).trim();
      const sizeStr = dec.decode(hdr.subarray(124, 136)).replace(/\0.*$/, '').trim();
      const size = parseInt(sizeStr || '0', 8) || 0;
      const typeFlag = hdr[156];
      const payload = tarBytes.subarray(offset + 512, offset + 512 + size);
      offset += 512 + Math.ceil(size / 512) * 512;

      if (typeFlag === 53) continue; // directory '5'
      if (name.startsWith('pads/') && payload.length >= 3) {
        const slot = payload[1] | (payload[2] << 8);
        if (slot >= 1 && slot <= 999) {
          padToSlot[name.replace('pads/', '').toUpperCase()] = slot;
        }
      } else if (name.startsWith('patterns/') && payload.length >= 4) {
        const patId = name.replace('patterns/', '').toUpperCase();
        patterns.push(patId);
        const grp = patId[0];
        const count = payload[2];
        let pOff = 4;
        for (let i = 0; i < count && pOff + 8 <= payload.length; i++) {
          const padByte = payload[pOff + 2];
          const vel = payload[pOff + 4];
          if (padByte !== 1 && (padByte % 8 === 0) && vel > 0) {
            const padNum = (padByte / 8) + 1;
            if (padNum >= 1 && padNum <= 12) {
              triggeredPads.add(`${grp}/P${String(padNum).padStart(2, '0')}`);
              totalEvents++;
            }
          }
          pOff += 8;
        }
      }
    }
    return { padToSlot, triggeredPads, patterns, totalEvents };
  }

  function calcPutChunkBytes(deviceChunk) {
    const maxBody = Math.max(0, deviceChunk - 6);
    const overhead = 11;
    if (maxBody <= overhead) return 433;
    const avail = maxBody - 1 - overhead;
    return Math.max(1, avail - Math.floor(avail / 8));
  }

  class EP133WebEngine {
    constructor() {
      this.midi = null;
      this.input = null;
      this.output = null;
      this.productByte = EP133_PRODUCT;
      this.deviceName = 'EP-133';
      this.reqId = 0x300;
      this.pending = null;
      this.rootDirHandle = null;
      this.cancelRequested = false;
      this.cachedSamples = [];
      this.metaCache = new Map();
      this.state = {
        running: false,
        active_job: null,
        jobs: {
          all: { status: 'idle', percent: 0, message: 'Ready', updated_at: null },
          records: { status: 'idle', percent: 0, message: 'Ready', updated_at: null },
          projects_all: { status: 'idle', percent: 0, message: 'Ready', updated_at: null },
          project_one: { status: 'idle', percent: 0, message: 'Ready', updated_at: null },
          set: { status: 'idle', percent: 0, message: 'Ready', updated_at: null },
          delete_records: { status: 'idle', percent: 0, message: 'Ready', updated_at: null },
          restore: { status: 'idle', percent: 0, message: 'Ready', updated_at: null },
          upload: { status: 'idle', percent: 0, message: 'Ready', updated_at: null },
        },
        logs: this._loadLogs(),
      };
    }

    _nowStr() {
      return new Date().toTimeString().slice(0, 8);
    }

    _loadLogs() {
      try {
        const raw = localStorage.getItem('ep133_activity_log');
        const arr = raw ? JSON.parse(raw) : [];
        return Array.isArray(arr) ? arr.slice(-50) : [];
      } catch (_) {
        return [];
      }
    }

    appendLog(msg) {
      this.state.logs.push(`[${this._nowStr()}] ${msg}`);
      this.state.logs = this.state.logs.slice(-50);
      try {
        localStorage.setItem('ep133_activity_log', JSON.stringify(this.state.logs));
      } catch (_) {}
    }

    _updateJob(jobId, status, percent, message) {
      this.state.jobs[jobId] = {
        status,
        percent: Math.max(0, Math.min(100, Math.round(percent))),
        message,
        updated_at: this._nowStr(),
      };
    }

    async initMidi() {
      if (!navigator.requestMIDIAccess) {
        throw new Error('WebMIDI not supported in this browser. Please use Chrome or Edge.');
      }
      if (!this.midi) {
        this.midi = await navigator.requestMIDIAccess({ sysex: true });
      }
      this._bindPorts();
      return Boolean(this.input && this.output);
    }

    _bindPorts() {
      if (!this.midi) return;
      const hints = ['ep-133', 'ep133', 'k.o', 'ep-1320', 'ep-40', 'riddim', 'teenage'];
      const match = (p) => hints.some((h) => (p.name || '').toLowerCase().includes(h));
      let foundIn = null;
      let foundOut = null;
      for (const p of this.midi.inputs.values()) {
        if (p.state === 'connected' && match(p)) { foundIn = p; break; }
      }
      for (const p of this.midi.outputs.values()) {
        if (p.state === 'connected' && match(p)) { foundOut = p; break; }
      }
      if (this.input && this.input !== foundIn) {
        this.input.onmidimessage = null;
      }
      this.input = foundIn;
      this.output = foundOut;
      if (this.input) {
        const upper = (this.input.name || 'EP-133').toUpperCase();
        this.productByte = upper.includes('40') ? EP40_PRODUCT : EP133_PRODUCT;
        this.deviceName = upper.includes('1320') ? 'EP-1320' : upper.includes('40') ? 'EP-40' : 'EP-133';
        this.input.onmidimessage = (ev) => this._onMidiMessage(ev);
      }
    }

    _onMidiMessage(ev) {
      const data = ev.data;
      if (!data || data.length < 7 || data[0] !== 0xF0 || data[data.length - 1] !== 0xF7) return;
      const body = data.subarray(1, data.length - 1);
      if (body[0] !== TE_MFR[0] || body[1] !== TE_MFR[1] || body[2] !== TE_MFR[2]) return;
      if (body[4] === DEBUG_MARKER) {
        const txt = new TextDecoder().decode(body.subarray(5));
        if (this.pending) {
          const p = this.pending;
          this.pending = null;
          clearTimeout(p.timer);
          p.reject(new Error(`Device debug frame: ${txt}`));
        }
        return;
      }
      if (!this.pending || body.length < 9 || body[4] !== 0x40) return;
      const expectedHi = 0x20 | ((this.pending.reqId >> 7) & 0x1F);
      if (body[5] !== expectedHi || body[6] !== (this.pending.reqId & 0x7F) || body[7] !== CMD_FILE) return;
      const status = body[8];
      const payload = unpack7(body.subarray(9));
      const p = this.pending;
      this.pending = null;
      clearTimeout(p.timer);
      if (status !== 0) {
        const reason = new TextDecoder().decode(payload).replace(/\0/g, '').trim();
        p.reject(new Error(`SysEx status ${status}: ${reason}`));
      } else {
        p.resolve(payload);
      }
    }

    request(rawPayload, timeoutMs = 4000) {
      if (!this.input || !this.output) return Promise.reject(new Error('EP device not connected'));
      const reqId = (this.reqId++) & 0x0FFF;
      const hi = (reqId >> 7) & 0x1F;
      const lo = reqId & 0x7F;
      const frame = [0xF0, ...TE_MFR, this.productByte, 0x40, (0x60 | hi) & 0x7F, lo, CMD_FILE, ...pack7(rawPayload), 0xF7];
      return new Promise((resolve, reject) => {
        const timer = setTimeout(() => {
          if (this.pending && this.pending.reqId === reqId) {
            this.pending = null;
            reject(new Error('SysEx request timed out'));
          }
        }, timeoutMs);
        this.pending = { reqId, resolve, reject, timer };
        this.output.send(frame);
      });
    }

    async fileInit() {
      const payload = await this.request([0x01, 0x01, 0x00, 0x40, 0x00, 0x00], 4000);
      if (payload.length >= 5) {
        const cs = ((payload[1] << 24) | (payload[2] << 16) | (payload[3] << 8) | payload[4]) >>> 0;
        if (cs > 0) return cs;
      }
      return 512;
    }

    async listNodes(nodeId) {
      const nodes = [];
      let page = 0;
      const dec = new TextDecoder();
      while (true) {
        const payload = await this.request([0x04, (page >> 8) & 0xFF, page & 0xFF, (nodeId >> 8) & 0xFF, nodeId & 0xFF], 4000);
        if (payload.length <= 2) break;
        let off = 2;
        while (off + 7 <= payload.length) {
          const id = (payload[off] << 8) | payload[off + 1];
          const flags = payload[off + 2];
          const size = ((payload[off + 3] << 24) | (payload[off + 4] << 16) | (payload[off + 5] << 8) | payload[off + 6]) >>> 0;
          let end = off + 7;
          while (end < payload.length && payload[end] !== 0) end++;
          const name = dec.decode(payload.subarray(off + 7, end));
          nodes.push({ id, flags, size, name });
          off = end + 1;
        }
        page++;
      }
      return nodes;
    }

    async getMetadata(fileId, key = null) {
      let text = '';
      let page = 0;
      const dec = new TextDecoder();
      const enc = new TextEncoder();
      while (true) {
        const req = [0x07, 0x02, (fileId >> 8) & 0xFF, fileId & 0xFF, (page >> 8) & 0xFF, page & 0xFF];
        if (key) req.push(...enc.encode(key), 0);
        const payload = await this.request(req, 4000);
        if (payload.length <= 2) break;
        const nul = payload.indexOf(0, 2);
        const chunk = payload.subarray(2, nul === -1 ? payload.length : nul);
        text += dec.decode(chunk);
        if (nul !== -1 || payload[payload.length - 1] === 0) break;
        page++;
      }
      if (!text) return {};
      try { return JSON.parse(text); } catch (_) { return {}; }
    }

    async setMetadata(fileId, obj) {
      const enc = new TextEncoder();
      const req = [0x07, 0x01, (fileId >> 8) & 0xFF, fileId & 0xFF, ...enc.encode(JSON.stringify(obj)), 0];
      await this.request(req, 4000);
    }

    async readFile(fileId, onProgress = null) {
      const openPayload = await this.request([0x03, 0x00, (fileId >> 8) & 0xFF, fileId & 0xFF, 0, 0, 0, 0], 5000);
      const size = ((openPayload[3] << 24) | (openPayload[4] << 16) | (openPayload[5] << 8) | openPayload[6]) >>> 0;
      const out = new Uint8Array(size);
      let written = 0;
      for (let p = 0; written < size; p++) {
        if (this.cancelRequested) throw new Error('Cancelled');
        const pl = await this.request([0x03, 0x01, (p >> 8) & 0xFF, p & 0xFF], 5000);
        const chunk = pl.subarray(2);
        if (chunk.length === 0) break;
        const take = Math.min(chunk.length, size - written);
        out.set(chunk.subarray(0, take), written);
        written += take;
        if (onProgress && (p % 8 === 0 || written >= size)) {
          onProgress(size > 0 ? written / size : 1);
        }
        if (p % 32 === 31) await sleep(0);
      }
      return out;
    }

    async writeFile(fileId, bytes, parentId, name, flags) {
      const chunkSize = await this.fileInit();
      const payloadBytes = calcPutChunkBytes(chunkSize);
      const enc = new TextEncoder();
      const sz = bytes.length;
      const initReq = [
        0x02, 0x00, flags,
        (fileId >> 8) & 0xFF, fileId & 0xFF,
        (parentId >> 8) & 0xFF, parentId & 0xFF,
        (sz >>> 24) & 0xFF, (sz >>> 16) & 0xFF, (sz >>> 8) & 0xFF, sz & 0xFF,
        ...enc.encode(name), 0,
      ];
      await this.request(initReq, 15000);
      let page = 0;
      for (let off = 0; off < bytes.length; off += payloadBytes) {
        if (this.cancelRequested) throw new Error('Cancelled');
        const chunk = bytes.subarray(off, off + payloadBytes);
        await this.request([0x02, 0x01, (page >> 8) & 0xFF, page & 0xFF, ...chunk], 15000);
        page++;
        await sleep(6);
      }
      await this.request([0x02, 0x01, (page >> 8) & 0xFF, page & 0xFF], 15000);
      await sleep(50);
      await this.fileInit();
    }

    async deleteFile(fileId) {
      await this.fileInit();
      await this.request([0x06, (fileId >> 8) & 0xFF, fileId & 0xFF], 10000);
    }

    _openHandleDB() {
      return new Promise((resolve, reject) => {
        if (!window.indexedDB) return resolve(null);
        const req = indexedDB.open('ep133_manager_db', 1);
        req.onupgradeneeded = () => {
          const db = req.result;
          if (!db.objectStoreNames.contains('handles')) db.createObjectStore('handles');
        };
        req.onsuccess = () => resolve(req.result);
        req.onerror = () => resolve(null);
      });
    }

    async loadSavedBackupDir() {
      if (this.rootDirHandle) return this.rootDirHandle;
      try {
        const db = await this._openHandleDB();
        if (!db) return null;
        const handle = await new Promise((resolve) => {
          const tx = db.transaction('handles', 'readonly');
          const req = tx.objectStore('handles').get('backup_root');
          req.onsuccess = () => resolve(req.result || null);
          req.onerror = () => resolve(null);
        });
        if (handle) this.rootDirHandle = handle;
      } catch (_) {}
      return this.rootDirHandle;
    }

    async _saveBackupDir(handle) {
      try {
        const db = await this._openHandleDB();
        if (!db) return;
        await new Promise((resolve) => {
          const tx = db.transaction('handles', 'readwrite');
          tx.objectStore('handles').put(handle, 'backup_root');
          tx.oncomplete = () => resolve();
          tx.onerror = () => resolve();
        });
      } catch (_) {}
    }

    async pickNewBackupDir() {
      if (!window.showDirectoryPicker) {
        throw new Error('Folder access requires Chrome or Edge (or run locally via ./start.sh).');
      }
      const handle = await window.showDirectoryPicker({ mode: 'readwrite' });
      this.rootDirHandle = handle;
      await this._saveBackupDir(handle);
      return handle;
    }

    async ensureBackupDir() {
      await this.loadSavedBackupDir();
      if (this.rootDirHandle) {
        try {
          let perm = await this.rootDirHandle.queryPermission({ mode: 'readwrite' });
          if (perm !== 'granted') {
            perm = await this.rootDirHandle.requestPermission({ mode: 'readwrite' });
          }
          if (perm === 'granted') return this.rootDirHandle;
        } catch (_) {}
      }
      return this.pickNewBackupDir();
    }

    async getSubDir(parts, create = true) {
      let dir = await this.ensureBackupDir();
      for (const p of parts) {
        dir = await dir.getDirectoryHandle(p, { create });
      }
      return dir;
    }

    async writeLocalFile(dirHandle, filename, data) {
      const fh = await dirHandle.getFileHandle(filename, { create: true });
      const wr = await fh.createWritable();
      await wr.write(data);
      await wr.close();
    }

    async checkPresence() {
      try {
        await this.initMidi();
        return Boolean(this.input && this.output);
      } catch (_) {
        return false;
      }
    }

    async getDeviceStatus() {
      const ok = await this.checkPresence();
      if (!ok) {
        return {
          connected: false, device: 'EP-133', model_code: 'EP-133',
          model_title: 'K.O. II', model_sub: 'サンプラー', spec_line: 'SAMPLER COMPOSER', groups: [],
        };
      }
      await this.fileInit();
      const rawNodes = await this.listNodes(SOUNDS_NODE_ID);
      const samples = [];
      for (const n of rawNodes) {
        if (n.id < 1 || n.id > 999) continue;
        const cacheKey = `${n.id}:${n.size}`;
        let meta = this.metaCache.get(cacheKey);
        if (!meta) {
          try {
            meta = await this.getMetadata(n.id);
          } catch (_) {
            meta = {};
          }
          this.metaCache.set(cacheKey, meta);
        }
        const metaName = (meta && typeof meta.name === 'string' && meta.name.trim()) ? meta.name.trim() : '';
        const finalName = metaName || n.name || `${String(n.id).padStart(3, '0')}.pcm`;
        const sr = Number(meta && meta.samplerate) || 0;
        const ch = Number(meta && meta.channels) || 1;
        samples.push({
          slot: n.id,
          name: finalName,
          size_bytes: n.size,
          samplerate: sr,
          channels: ch,
        });
      }
      this.cachedSamples = samples;
      const usedBytes = samples.reduce((a, s) => a + s.size_bytes, 0);
      const capacityBytes = usedBytes > 64 * 1024 * 1024 ? 127801344 : 67108864;
      const freeBytes = Math.max(0, capacityBytes - usedBytes);
      const nominal = capacityBytes > 80 * 1024 * 1024 ? 128 : 64;

      const buckets = {};
      for (const [k, label, color] of GROUP_DEFS) {
        buckets[k] = { key: k, label, color, bytes: 0, count: 0 };
      }
      for (const s of samples) {
        const g = classifySample(s);
        buckets[g].bytes += s.size_bytes;
        buckets[g].count += 1;
      }
      const groups = [];
      for (const [k] of GROUP_DEFS) {
        const b = buckets[k];
        if (b.count > 0) {
          b.mb = Number((b.bytes / (1024 * 1024)).toFixed(2));
          b.percent = Number(((b.bytes / capacityBytes) * 100).toFixed(2));
          groups.push(b);
        }
      }
      const rec = groups.find((g) => g.key === 'RECORDINGS');
      const recording_slots = samples
        .filter((s) => classifySample(s) === 'RECORDINGS')
        .map((s) => ({ slot: s.slot, mb: Number((s.size_bytes / (1024 * 1024)).toFixed(2)) }))
        .sort((a, b) => a.slot - b.slot);
      return {
        connected: true,
        device: this.deviceName,
        model_code: this.deviceName,
        model_title: this.deviceName === 'EP-1320' ? 'MEDIEVAL' : this.deviceName === 'EP-40' ? 'RIDDIM' : 'K.O. II',
        model_sub: this.deviceName === 'EP-1320' ? 'EP-1320' : this.deviceName === 'EP-40' ? 'EP-40' : 'サンプラー',
        spec_line: `${nominal} MB SAMPLER COMPOSER`,
        firmware: null,
        samples_used: samples.length,
        capacity_mb: Number((capacityBytes / (1024 * 1024)).toFixed(2)),
        used_mb: Number((usedBytes / (1024 * 1024)).toFixed(2)),
        free_mb: Number((freeBytes / (1024 * 1024)).toFixed(2)),
        percent: Math.round((usedBytes / capacityBytes) * 100),
        groups,
        recordings_count: rec ? rec.count : 0,
        recordings_mb: rec ? rec.mb : 0,
        recording_slots,
      };
    }

    async listBackups() {
      const empty = { full: [], records: [], projects: [], sets: [] };
      if (!this.rootDirHandle) return empty;
      const records = [];
      const projects = [];
      const sets = [];
      try {
        const recRoot = await this.getSubDir(['archive', 'records'], false);
        for await (const [name, h] of recRoot.entries()) {
          if (h.kind === 'directory') {
            let count = 0, bytes = 0;
            for await (const [fn, fh] of h.entries()) {
              if (fh.kind === 'file' && fn.endsWith('.wav')) {
                count++; bytes += (await fh.getFile()).size;
              }
            }
            records.push({ name, count, mb: Number((bytes / (1024 * 1024)).toFixed(2)) });
          }
        }
      } catch (_) {}
      try {
        const projRoot = await this.getSubDir(['projects'], false);
        for await (const [name, h] of projRoot.entries()) {
          if (h.kind === 'directory') {
            const m = name.match(/^project_(\d{2})_/);
            let count = 0;
            try {
              const sdir = await h.getDirectoryHandle('samples');
              for await (const [fn, fh] of sdir.entries()) {
                if (fh.kind === 'file' && fn.endsWith('.wav')) count++;
              }
            } catch (_) {}
            projects.push({ name, project: m ? parseInt(m[1], 10) : 1, samples: count });
          }
        }
      } catch (_) {}
      try {
        const setRoot = await this.getSubDir(['archive', 'set'], false);
        for await (const [name, h] of setRoot.entries()) {
          if (h.kind === 'directory') {
            let count = 0, bytes = 0;
            for await (const [, ch] of h.entries()) {
              if (ch.kind === 'directory') {
                for await (const [fn, fh] of ch.entries()) {
                  if (fh.kind === 'file' && fn.endsWith('.wav')) {
                    count++; bytes += (await fh.getFile()).size;
                  }
                }
              }
            }
            sets.push({ name, count, mb: Number((bytes / (1024 * 1024)).toFixed(2)) });
          }
        }
      } catch (_) {}
      records.sort((a, b) => b.name.localeCompare(a.name));
      projects.sort((a, b) => b.name.localeCompare(a.name));
      sets.sort((a, b) => b.name.localeCompare(a.name));
      const dates = Array.from(new Set([...records.map((x) => x.name), ...sets.map((x) => x.name)])).sort().reverse();
      const full = [];
      for (const d of dates) {
        const parts = [];
        if (sets.some((x) => x.name === d)) parts.push('LIB');
        if (records.some((x) => x.name === d)) parts.push('REC');
        const pc = projects.filter((p) => p.name.endsWith(`_${d}`)).length;
        if (pc) parts.push(`${pc} PRO`);
        if (parts.length >= 2) full.push({ name: d, summary: parts.join(' + ') });
      }
      return { full, records, projects, sets };
    }

    async _downloadSampleWav(slot, onProgress = null) {
      await this.fileInit();
      const meta = await this.getMetadata(slot).catch(() => ({}));
      const pcm = await this.readFile(slot, onProgress);
      const sr = Number(meta.samplerate) || 46875;
      const ch = Number(meta.channels) || 1;
      return pcmToWav(pcm, sr, ch);
    }

    async _backupSamplesList(jobId, list, outDirFn, basePct, spanPct, label) {
      const total = list.length;
      for (let i = 0; i < total; i++) {
        if (this.cancelRequested) throw new Error('Cancelled');
        const s = list[i];
        const slotStr = String(s.slot).padStart(3, '0');
        const fileBasePct = basePct + (spanPct * i) / Math.max(1, total);
        const fileSpanPct = spanPct / Math.max(1, total);
        const msg = `${label}: [${i + 1}/${total}] Slot ${slotStr}`;
        this._updateJob(jobId, 'running', Math.round(fileBasePct), msg);
        const wav = await this._downloadSampleWav(s.slot, (ratio) => {
          const livePct = Math.round(fileBasePct + fileSpanPct * ratio);
          this._updateJob(jobId, 'running', livePct, msg);
        });
        const dir = await outDirFn(s);
        const fname = `${slotStr}_${safeName(s.name)}.wav`;
        await this.writeLocalFile(dir, fname, wav);
      }
    }

    async _backupProjectOne(jobId, projNum, dateStr, triggeredOnly, basePct, spanPct) {
      const fid = 3000 + (projNum - 1) * 1000;
      this._updateJob(jobId, 'running', basePct + 2, `Reading Project P0${projNum}...`);
      await this.fileInit();
      const tarBytes = await this.readFile(fid);
      const pDir = await this.getSubDir(['projects', `project_${String(projNum).padStart(2, '0')}_${dateStr}`], true);
      const sDir = await pDir.getDirectoryHandle('samples', { create: true });
      await this.writeLocalFile(pDir, 'project.tar', tarBytes);

      const parsed = parseProjectTar(tarBytes);
      const slotSet = new Set();
      for (const [padId, slot] of Object.entries(parsed.padToSlot)) {
        if (!triggeredOnly || parsed.triggeredPads.has(padId)) slotSet.add(slot);
      }
      const catalogMap = Object.fromEntries(this.cachedSamples.map((s) => [s.slot, s]));
      const chosen = Array.from(slotSet).sort((a, b) => a - b).map((sl) => catalogMap[sl]).filter(Boolean);
      await this._backupSamplesList(jobId, chosen, async () => sDir, basePct + Math.round(spanPct * 0.15), Math.round(spanPct * 0.85), `P0${projNum}`);
    }

    startJob(jobId, params = {}) {
      if (this.state.running) return { ok: false, error: 'Another job is currently running.' };
      this.state.running = true;
      this.state.active_job = jobId;
      this.cancelRequested = false;
      this._runJob(jobId, params);
      return { ok: true, job: jobId };
    }

    cancelJob() {
      this.cancelRequested = true;
      this.appendLog('Cancel requested by user...');
      return { ok: true };
    }

    async _runJob(jobId, params) {
      const dateStr = new Date().toISOString().slice(0, 10);
      try {
        this._updateJob(jobId, 'running', 1, 'Starting...');
        this.appendLog(`Started (WebMIDI): ${jobId}`);
        if (jobId !== 'delete_records' && jobId !== 'upload') {
          await this.ensureBackupDir();
        }
        if (!this.cachedSamples.length) await this.getDeviceStatus();

        if (jobId === 'records') {
          const targetSlot = params.slot ? Number(params.slot) : null;
          const recs = this.cachedSamples.filter(
            (s) => classifySample(s) === 'RECORDINGS' && (!targetSlot || s.slot === targetSlot)
          );
          const dir = await this.getSubDir(['archive', 'records', dateStr], true);
          await this._backupSamplesList(jobId, recs, async () => dir, 5, 92, targetSlot ? `Slot ${String(targetSlot).padStart(3, '0')}` : 'Records');
        } else if (jobId === 'set') {
          const grps = Array.isArray(params.groups) && params.groups.length ? new Set(params.groups.map((g) => g.toUpperCase())) : null;
          const list = grps ? this.cachedSamples.filter((s) => grps.has(classifySample(s))) : this.cachedSamples;
          const suffix = grps ? '_' + Array.from(grps).sort().join('_') : '';
          const root = await this.getSubDir(['archive', 'set', `${dateStr}${suffix}`], true);
          await this._backupSamplesList(jobId, list, async (s) => root.getDirectoryHandle(categoryFolder(s.slot), { create: true }), 5, 92, 'Library');
        } else if (jobId === 'project_one') {
          await this._backupProjectOne(jobId, Number(params.project || 1), dateStr, params.triggered_only !== false, 5, 93);
        } else if (jobId === 'projects_all') {
          for (let p = 1; p <= 9; p++) {
            await this._backupProjectOne(jobId, p, dateStr, params.triggered_only !== false, 5 + Math.round(((p - 1) * 92) / 9), 10);
          }
        } else if (jobId === 'all') {
          const recs = this.cachedSamples.filter((s) => classifySample(s) === 'RECORDINGS');
          const rDir = await this.getSubDir(['archive', 'records', dateStr], true);
          await this._backupSamplesList(jobId, recs, async () => rDir, 3, 30, 'Records');
          for (let p = 1; p <= 9; p++) {
            await this._backupProjectOne(jobId, p, dateStr, params.triggered_only !== false, 34 + Math.round(((p - 1) * 32) / 9), 3);
          }
          const sRoot = await this.getSubDir(['archive', 'set', dateStr], true);
          await this._backupSamplesList(jobId, this.cachedSamples, async (s) => sRoot.getDirectoryHandle(categoryFolder(s.slot), { create: true }), 67, 31, 'Library');
        } else if (jobId === 'delete_records') {
          const grps = new Set((Array.isArray(params.groups) && params.groups.length ? params.groups : ['RECORDINGS']).map((g) => g.toUpperCase()));
          const list = this.cachedSamples.filter((s) => grps.has(classifySample(s)));
          for (let i = 0; i < list.length; i++) {
            if (this.cancelRequested) throw new Error('Cancelled');
            const s = list[i];
            this._updateJob(jobId, 'running', 5 + Math.round((90 * i) / Math.max(1, list.length)), `Deleting slot ${String(s.slot).padStart(3, '0')}`);
            await this.deleteFile(s.slot);
          }
        } else if (jobId === 'upload') {
          const files = params.rawFiles || [];
          const grp = String(params.group || 'AUTO').toUpperCase();
          const used = new Set(this.cachedSamples.map((s) => s.slot));
          const [lo, hi] = GROUP_RANGES[grp] || [700, 899];
          const free = [];
          for (let sl = lo; sl <= hi; sl++) if (!used.has(sl)) free.push(sl);
          for (let i = 0; i < files.length; i++) {
            if (this.cancelRequested) throw new Error('Cancelled');
            const f = files[i];
            let slot = null;
            if (grp === 'AUTO') {
              const m = f.name.match(/^(\d{3})[_\-\s]/);
              if (m) slot = parseInt(m[1], 10);
            }
            if (!slot) slot = free.shift();
            if (!slot) break;
            this._updateJob(jobId, 'running', 5 + Math.round((90 * i) / Math.max(1, files.length)), `Uploading ${f.name} -> ${String(slot).padStart(3, '0')}`);
            const wavBytes = new Uint8Array(await f.arrayBuffer());
            const { pcm, sampleRate, channels } = parseWav(wavBytes);
            await this.writeFile(slot, pcm, SOUNDS_NODE_ID, `${String(slot).padStart(3, '0')}.pcm`, SOUND_CREATE_FLAGS);
            await this.setMetadata(slot, { samplerate: sampleRate, channels, format: 's16', name: safeName(f.name).slice(0, 20) });
          }
        } else if (jobId === 'restore') {
          await this._runRestore(jobId, params);
        }

        this._updateJob(jobId, 'done', 100, 'Done');
        this.appendLog(`Finished: ${jobId}`);
      } catch (err) {
        if (this.cancelRequested || err.message === 'Cancelled') {
          this._updateJob(jobId, 'idle', 0, 'Cancelled');
          this.appendLog(`Cancelled: ${jobId}`);
        } else {
          this._updateJob(jobId, 'error', this.state.jobs[jobId].percent, err.message || 'Error');
          this.appendLog(`Error (${jobId}): ${err.message}`);
        }
      } finally {
        this.state.running = false;
        this.state.active_job = null;
        this.cancelRequested = false;
      }
    }

    async _uploadWavsFromDir(jobId, dirHandle, basePct, spanPct, label) {
      const items = [];
      for await (const [fn, fh] of dirHandle.entries()) {
        if (fh.kind === 'file' && fn.endsWith('.wav')) {
          const m = fn.match(/^(\d{3})_/);
          if (m) items.push([parseInt(m[1], 10), fh, fn]);
        }
      }
      items.sort((a, b) => a[0] - b[0]);
      for (let i = 0; i < items.length; i++) {
        if (this.cancelRequested) throw new Error('Cancelled');
        const [slot, fh, fn] = items[i];
        this._updateJob(jobId, 'running', basePct + Math.round((spanPct * i) / Math.max(1, items.length)), `${label}: [${i + 1}/${items.length}] Slot ${String(slot).padStart(3, '0')}`);
        const wavBytes = new Uint8Array(await (await fh.getFile()).arrayBuffer());
        const { pcm, sampleRate, channels } = parseWav(wavBytes);
        await this.writeFile(slot, pcm, SOUNDS_NODE_ID, `${String(slot).padStart(3, '0')}.pcm`, SOUND_CREATE_FLAGS);
        await this.setMetadata(slot, { samplerate: sampleRate, channels, format: 's16', name: safeName(fn.slice(4)).slice(0, 20) });
      }
    }

    async _runRestore(jobId, params) {
      const { kind, name, target_project } = params;
      if (kind === 'records') {
        const dir = await this.getSubDir(['archive', 'records', name], false);
        await this._uploadWavsFromDir(jobId, dir, 5, 92, 'Restore Rec');
      } else if (kind === 'set') {
        const root = await this.getSubDir(['archive', 'set', name], false);
        const dirs = [];
        for await (const [, ch] of root.entries()) if (ch.kind === 'directory') dirs.push(ch);
        for (let i = 0; i < dirs.length; i++) {
          await this._uploadWavsFromDir(jobId, dirs[i], 5 + Math.round((90 * i) / Math.max(1, dirs.length)), Math.round(90 / Math.max(1, dirs.length)), 'Restore Lib');
        }
      } else if (kind === 'project') {
        const pnum = Number(target_project || 1);
        const pDir = await this.getSubDir(['projects', name], false);
        try {
          const sDir = await pDir.getDirectoryHandle('samples');
          await this._uploadWavsFromDir(jobId, sDir, 5, 70, `Restore P0${pnum}`);
        } catch (_) {}
        const tarFile = await (await pDir.getFileHandle('project.tar')).getFile();
        const tarBytes = new Uint8Array(await tarFile.arrayBuffer());
        this._updateJob(jobId, 'running', 82, `Writing Project P0${pnum}...`);
        await this.writeFile(3000 + (pnum - 1) * 1000, tarBytes, PROJECTS_NODE_ID, String(pnum).padStart(2, '0'), PROJECT_CREATE_FLAGS);
        await this.setMetadata(PROJECTS_NODE_ID, { active: 3000 + (pnum - 1) * 1000 });
      } else if (kind === 'full') {
        try {
          const root = await this.getSubDir(['archive', 'set', name], false);
          for await (const [, ch] of root.entries()) {
            if (ch.kind === 'directory') await this._uploadWavsFromDir(jobId, ch, 5, 45, 'Restore Lib');
          }
        } catch (_) {}
        try {
          const rDir = await this.getSubDir(['archive', 'records', name], false);
          await this._uploadWavsFromDir(jobId, rDir, 50, 25, 'Restore Rec');
        } catch (_) {}
        try {
          const pRoot = await this.getSubDir(['projects'], false);
          for await (const [pn, ph] of pRoot.entries()) {
            const m = pn.match(/^project_(\d{2})_/);
            if (ph.kind === 'directory' && m && pn.endsWith(`_${name}`)) {
              const pnum = parseInt(m[1], 10);
              const tarBytes = new Uint8Array(await (await (await ph.getFileHandle('project.tar')).getFile()).arrayBuffer());
              await this.writeFile(3000 + (pnum - 1) * 1000, tarBytes, PROJECTS_NODE_ID, String(pnum).padStart(2, '0'), PROJECT_CREATE_FLAGS);
            }
          }
        } catch (_) {}
      }
    }
  }

  global.EP133WebEngine = EP133WebEngine;
})(window);
