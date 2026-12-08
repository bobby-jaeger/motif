import { Sequencer, WorkletSynthesizer } from 'spessasynth_lib';
import { getSoundFontPresets } from './soundfontPresets.js';

const SOUNDFONT_CACHE_NAME = 'motif-soundfonts-v1';

export { getSoundFontPresets };

export function isZeroDurationMidi(buffer) {
    if (!buffer || buffer.byteLength < 14) return false;
    const bytes = new Uint8Array(buffer);
    const view = new DataView(buffer);

    if (bytes[0] !== 0x4d || bytes[1] !== 0x54 || bytes[2] !== 0x68 || bytes[3] !== 0x64) {
        return false;
    }

    const headerLen = view.getUint32(4, false);
    if (headerLen < 6 || 8 + headerLen > bytes.length) return false;
    const numTracks = view.getUint16(10, false);
    if (numTracks === 0) return true;

    let offset = 8 + headerLen;
    let parsedTracks = 0;

    const readVLQ = (end) => {
        let value = 0;
        while (offset < end) {
            const b = bytes[offset++];
            value = (value << 7) | (b & 0x7f);
            if ((b & 0x80) === 0) return value;
        }
        return -1;
    };

    for (let t = 0; t < numTracks && offset + 8 <= bytes.length; t++) {
        if (bytes[offset] !== 0x4d || bytes[offset + 1] !== 0x54 || bytes[offset + 2] !== 0x72 || bytes[offset + 3] !== 0x6b) {
            return false;
        }
        const trackLen = view.getUint32(offset + 4, false);
        offset += 8;
        const trackEnd = Math.min(offset + trackLen, bytes.length);
        parsedTracks++;

        let runningStatus = 0;
        let trackTicks = 0;

        while (offset < trackEnd) {
            const delta = readVLQ(trackEnd);
            if (delta < 0) break;
            trackTicks += delta;
            if (trackTicks > 0) return false;

            if (offset >= trackEnd) break;
            let status = bytes[offset];
            if (status < 0x80) {
                if (runningStatus === 0) break;
                status = runningStatus;
            } else {
                offset++;
                runningStatus = status < 0xf0 ? status : 0;
            }

            if (status === 0xff) {
                if (offset >= trackEnd) break;
                offset++;
                const metaLen = readVLQ(trackEnd);
                if (metaLen < 0) break;
                offset += metaLen;
            } else if (status === 0xf0 || status === 0xf7) {
                const sysexLen = readVLQ(trackEnd);
                if (sysexLen < 0) break;
                offset += sysexLen;
            } else {
                const high = status & 0xf0;
                if (high === 0xc0 || high === 0xd0) {
                    offset += 1;
                } else if (high === 0x80 || high === 0x90 || high === 0xa0 || high === 0xb0 || high === 0xe0) {
                    offset += 2;
                } else {
                    break;
                }
            }
        }
        offset = trackEnd;
    }

    return parsedTracks > 0;
}

export class PlaygroundAudioEngine {
    constructor(baseUrl, callbacks = {}) {
        const normalized = baseUrl.endsWith('/') ? baseUrl : `${baseUrl}/`;
        this.baseUrl = normalized;
        this.workletUrl = `${normalized}spessasynth_processor.min.js`;
        this.presets = getSoundFontPresets(normalized);
        this.callbacks = callbacks;

        this.audioContext = null;
        this.gainNode = null;
        this.synth = null;
        this.sequencer = null;

        this.loadedSoundFontId = null;
        this.loadedSoundFontLabel = '';
        this.isLoadingSoundFont = false;
        this.bankSeq = 0;

        this.isPlaying = false;
        this.hasLoadedSong = false;
        this.hasFinished = false;
        this.isLooping = false;
        this.currentDuration = 0;
        this.currentTargetName = '';
        this.pendingSongLoads = 0;
        this.pendingAutoPlay = false;
        this.playbackRate = 1;
        this.volume = 1;
        this.progressTimer = null;
        this.wakeLockSentinel = null;
        this.isRequestingWakeLock = false;
        this.boundVisibilityHandler = null;
    }

    async acquireWakeLock() {
        if (
            !this.isPlaying
            || this.wakeLockSentinel
            || this.isRequestingWakeLock
            || typeof navigator === 'undefined'
            || !navigator.wakeLock?.request
        ) {
            return;
        }
        this.isRequestingWakeLock = true;
        try {
            const sentinel = await navigator.wakeLock.request('screen');
            if (!this.isPlaying) {
                sentinel.release().catch(() => {});
                return;
            }
            this.wakeLockSentinel = sentinel;
            sentinel.addEventListener('release', () => {
                if (this.wakeLockSentinel === sentinel) {
                    this.wakeLockSentinel = null;
                }
            });
        } catch {
            // Wake lock can fail if unsupported, hidden, or low-battery mode is active
        } finally {
            this.isRequestingWakeLock = false;
        }
    }

    releaseWakeLock() {
        const sentinel = this.wakeLockSentinel;
        this.wakeLockSentinel = null;
        if (sentinel) {
            sentinel.release().catch(() => {});
        }
    }

    emitState(patch = {}) {
        if (this.isPlaying) {
            this.acquireWakeLock();
        } else {
            this.releaseWakeLock();
        }
        if (this.callbacks.onStateChange) {
            this.callbacks.onStateChange({
                isPlaying: this.isPlaying,
                hasLoadedSong: this.hasLoadedSong,
                hasFinished: this.hasFinished,
                isLooping: this.isLooping,
                duration: this.currentDuration,
                targetName: this.currentTargetName,
                loadedSoundFontId: this.loadedSoundFontId,
                loadedSoundFontLabel: this.loadedSoundFontLabel,
                isLoadingSoundFont: this.isLoadingSoundFont,
                ...patch,
            });
        }
    }

    emitTime(currentTime) {
        if (this.callbacks.onTimeUpdate) {
            const safeTime = Number.isFinite(currentTime) && currentTime >= 0 ? currentTime : 0;
            const safeDuration = Number.isFinite(this.currentDuration) && this.currentDuration >= 0 ? this.currentDuration : 0;
            this.callbacks.onTimeUpdate(safeTime, safeDuration);
        }
    }

    emitStatus(text) {
        if (this.callbacks.onStatus) {
            this.callbacks.onStatus(text);
        }
    }

    async getCachedPresetIds() {
        const cached = new Set();
        if (typeof caches === 'undefined') return cached;
        try {
            const cache = await caches.open(SOUNDFONT_CACHE_NAME);
            for (const preset of this.presets) {
                const match = await cache.match(preset.url);
                if (match) cached.add(preset.id);
            }
        } catch {
            // Cache API may be unavailable in private contexts
        }
        return cached;
    }

    async ensureEngine() {
        if (!this.boundVisibilityHandler && typeof document !== 'undefined') {
            this.boundVisibilityHandler = () => {
                if (document.visibilityState === 'visible' && this.isPlaying) {
                    this.acquireWakeLock();
                }
            };
            document.addEventListener('visibilitychange', this.boundVisibilityHandler);
        }
        if (!this.audioContext) {
            const AudioCtx = window.AudioContext || window.webkitAudioContext;
            this.audioContext = new AudioCtx();

            const workletRes = await fetch(this.workletUrl);
            if (!workletRes.ok) {
                throw new Error(`Failed to fetch AudioWorklet script: HTTP ${workletRes.status}`);
            }
            const scriptText = await workletRes.text();
            const blob = new Blob([scriptText], { type: 'application/javascript; charset=utf-8' });
            const blobUrl = URL.createObjectURL(blob);
            try {
                await this.audioContext.audioWorklet.addModule(blobUrl);
            } finally {
                URL.revokeObjectURL(blobUrl);
            }

            this.gainNode = this.audioContext.createGain();
            this.gainNode.gain.value = this.volume;
            this.gainNode.connect(this.audioContext.destination);

            this.synth = new WorkletSynthesizer(this.audioContext);
            this.synth.connect(this.gainNode);

            this.sequencer = new Sequencer(this.synth);
            this.sequencer.eventHandler.addEvent('timeChange', 'pg-time', (event) => {
                const time = typeof event === 'number' ? event : event?.newTime;
                if (Number.isFinite(time)) {
                    this.emitTime(time);
                }
            });
            this.sequencer.eventHandler.addEvent('songEnded', 'pg-ended', () => {
                if (this.sequencer.isLoading || this.pendingSongLoads > 0) return;
                if (this.isLooping) {
                    this.sequencer.currentTime = 0;
                    this.sequencer.play();
                    this.isPlaying = true;
                    this.hasFinished = false;
                    this.emitStatus(this.currentTargetName ? `Playing: ${this.currentTargetName}` : 'Playing');
                    this.emitState();
                } else {
                    this.isPlaying = false;
                    this.hasFinished = true;
                    this.stopProgressTimer();
                    this.emitTime(this.currentDuration);
                    this.emitStatus(this.currentTargetName ? `Finished: ${this.currentTargetName}` : 'Finished');
                    this.emitState();
                }
            });
            this.sequencer.eventHandler.addEvent('songChange', 'pg-song-change', () => {
                if (this.pendingSongLoads > 0) this.pendingSongLoads -= 1;
                if (this.pendingSongLoads > 0) return;
                this.currentDuration = this.sequencer.duration;
                if (this.pendingAutoPlay) {
                    this.pendingAutoPlay = false;
                    this.hasLoadedSong = true;
                    this.hasFinished = false;
                    this.isPlaying = true;
                    this.sequencer.currentTime = 0;
                    this.sequencer.play();
                    this.startProgressTimer();
                    this.emitTime(0);
                    this.emitStatus(this.currentTargetName ? `Playing: ${this.currentTargetName}` : 'Playing');
                    this.emitState();
                } else {
                    this.emitTime(this.sequencer.currentTime);
                    this.emitState();
                }
            });
            this.sequencer.eventHandler.addEvent('midiError', 'pg-error', (err) => {
                if (this.pendingSongLoads > 0) this.pendingSongLoads -= 1;
                this.pendingAutoPlay = false;
                this.isPlaying = false;
                this.stopProgressTimer();
                this.emitStatus(`MIDI Error: ${err?.message || err}`);
                this.emitState();
            });
        }

        if (this.audioContext.state === 'suspended') {
            await this.audioContext.resume();
        }
    }

    async applySoundFontBuffer(buffer, id, label) {
        await this.ensureEngine();
        await this.synth.isReady;
        const prevIds = this.synth.soundBankManager.soundBankList.map((bank) => bank.id);
        const bankId = `bank-${++this.bankSeq}`;
        await this.synth.soundBankManager.addSoundBank(buffer, bankId);
        for (const prevId of prevIds) {
            await this.synth.soundBankManager.deleteSoundBank(prevId);
        }
        this.loadedSoundFontId = id;
        this.loadedSoundFontLabel = label;
    }

    async loadPresetSoundFont(presetId, onProgress) {
        const preset = this.presets.find((p) => p.id === presetId);
        if (!preset) {
            throw new Error(`Unknown SoundFont preset: ${presetId}`);
        }

        this.isLoadingSoundFont = true;
        this.emitState();

        try {
            await this.ensureEngine();

            let buffer = null;
            let cache = null;
            if (typeof caches !== 'undefined') {
                try {
                    cache = await caches.open(SOUNDFONT_CACHE_NAME);
                    const cachedResponse = await cache.match(preset.url);
                    if (cachedResponse) {
                        this.emitStatus(`Loading cached ${preset.label}...`);
                        buffer = await cachedResponse.arrayBuffer();
                    }
                } catch {
                    cache = null;
                }
            }

            let cacheCopy = null;
            if (!buffer) {
                this.emitStatus(`Downloading ${preset.label} (${preset.sizeLabel})...`);
                const response = await fetch(preset.url);
                if (!response.ok) {
                    throw new Error(`Failed to fetch ${preset.label}: HTTP ${response.status}`);
                }

                const contentLength = Number(response.headers.get('content-length')) || preset.approxBytes;
                if (response.body && typeof response.body.getReader === 'function') {
                    const reader = response.body.getReader();
                    const chunks = [];
                    let loaded = 0;
                    let lastProgressAt = 0;
                    while (true) {
                        const { done, value } = await reader.read();
                        if (done) break;
                        chunks.push(value);
                        loaded += value.byteLength;
                        const now = performance.now();
                        if (onProgress && now - lastProgressAt >= 100) {
                            lastProgressAt = now;
                            onProgress({ loaded, total: contentLength });
                        }
                    }
                    if (onProgress) {
                        onProgress({ loaded, total: Math.max(contentLength, loaded) });
                    }
                    const merged = new Uint8Array(loaded);
                    let offset = 0;
                    for (const chunk of chunks) {
                        merged.set(chunk, offset);
                        offset += chunk.byteLength;
                    }
                    buffer = merged.buffer;
                } else {
                    buffer = await response.arrayBuffer();
                }

                if (cache) {
                    cacheCopy = buffer.slice(0);
                }
            }

            if (cache && cacheCopy) {
                cache
                    .put(
                        preset.url,
                        new Response(cacheCopy, {
                            headers: { 'Content-Type': 'application/octet-stream' },
                        }),
                    )
                    .then(() => {
                        this.callbacks.onCacheUpdated?.();
                    })
                    .catch(() => {
                        // Ignore cache storage quota failures cleanly
                    });
            }

            this.emitStatus(`Initializing ${preset.label} synthesizer...`);
            await this.applySoundFontBuffer(buffer, preset.id, preset.label);
            this.emitStatus(`${preset.label} ready`);
        } finally {
            this.isLoadingSoundFont = false;
            this.emitState();
        }
    }

    async loadCustomSoundFont(file) {
        this.isLoadingSoundFont = true;
        this.emitState();
        try {
            await this.ensureEngine();
            this.emitStatus(`Loading ${file.name}...`);
            const buffer = await file.arrayBuffer();
            await this.applySoundFontBuffer(buffer, `custom:${file.name}`, file.name);
            this.emitStatus(`Loaded ${file.name}`);
        } finally {
            this.isLoadingSoundFont = false;
            this.emitState();
        }
    }

    stopCurrentPlayback() {
        this.stopProgressTimer();
        this.pendingAutoPlay = false;
        if (this.sequencer) {
            this.sequencer.pause();
        }
        if (this.synth && typeof this.synth.stopAll === 'function') {
            this.synth.stopAll(true);
        }
        this.isPlaying = false;
        this.hasFinished = false;
        this.currentDuration = 0;
        this.emitTime(0);
        this.emitState();
    }

    async playMidi(midiBytes, targetName = '') {
        await this.ensureEngine();
        if (!this.loadedSoundFontId) {
            throw new Error('Select a SoundFont before playing.');
        }

        const bytes = midiBytes instanceof Uint8Array ? midiBytes : new Uint8Array(midiBytes);
        const buffer = (bytes.byteOffset === 0 && bytes.byteLength === bytes.buffer.byteLength)
            ? bytes.buffer.slice(0)
            : bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);

        if (this.isPlaying || this.hasLoadedSong || this.pendingSongLoads > 0) {
            this.stopCurrentPlayback();
        }

        if (isZeroDurationMidi(buffer)) {
            this.currentTargetName = targetName;
            this.hasLoadedSong = false;
            this.hasFinished = false;
            this.isPlaying = false;
            this.currentDuration = 0;
            this.emitTime(0);
            this.emitStatus(targetName ? `Nothing to play: ${targetName}` : 'Nothing to play');
            this.emitState();
            return;
        }

        this.currentTargetName = targetName;
        this.pendingAutoPlay = true;
        this.pendingSongLoads += 1;
        this.emitStatus('Loading MIDI...');
        this.sequencer.loadNewSongList([{ binary: buffer, fileName: 'song.mid' }]);
        this.sequencer.playbackRate = this.playbackRate;
        this.sequencer.loopCount = this.isLooping ? -1 : 0;
        this.emitState();
    }

    async togglePlay() {
        if (!this.sequencer || !this.hasLoadedSong) return;
        await this.ensureEngine();
        if (this.isPlaying) {
            this.sequencer.pause();
            this.isPlaying = false;
            this.stopProgressTimer();
            this.emitStatus(this.currentTargetName ? `Paused: ${this.currentTargetName}` : 'Paused');
        } else {
            if (this.hasFinished || this.sequencer.isFinished) {
                this.sequencer.currentTime = 0;
                this.emitTime(0);
                this.hasFinished = false;
            }
            this.sequencer.play();
            this.isPlaying = true;
            this.startProgressTimer();
            this.emitStatus(this.currentTargetName ? `Playing: ${this.currentTargetName}` : 'Playing');
        }
        this.emitState();
    }

    restart() {
        if (!this.sequencer || !this.hasLoadedSong) return;
        this.sequencer.currentTime = 0;
        this.hasFinished = false;
        this.emitTime(0);
        if (!this.isPlaying) {
            this.emitStatus(this.currentTargetName ? `Paused: ${this.currentTargetName}` : 'Paused');
        }
        this.emitState();
    }

    setLoop(enabled) {
        this.isLooping = Boolean(enabled);
        if (this.sequencer) {
            this.sequencer.loopCount = this.isLooping ? -1 : 0;
        }
        this.emitState();
    }

    seekFraction(fraction) {
        if (!this.sequencer || this.currentDuration <= 0) return;
        const clamped = Math.max(0, Math.min(1, fraction));
        const targetTime = clamped * this.currentDuration;
        this.sequencer.currentTime = targetTime;
        if (this.hasFinished && targetTime < this.currentDuration) {
            this.hasFinished = false;
            if (!this.isPlaying) {
                this.emitStatus(this.currentTargetName ? `Paused: ${this.currentTargetName}` : 'Paused');
            }
        }
        this.emitTime(targetTime);
        this.emitState();
    }

    setPlaybackRate(rate) {
        this.playbackRate = rate;
        if (this.sequencer) {
            this.sequencer.playbackRate = rate;
        }
    }

    setVolume(vol) {
        this.volume = vol;
        if (this.gainNode) {
            this.gainNode.gain.value = vol;
        }
    }

    startProgressTimer() {
        this.stopProgressTimer();
        this.progressTimer = setInterval(() => {
            if (this.sequencer && this.isPlaying) {
                this.emitTime(this.sequencer.currentTime);
            }
        }, 40);
    }

    stopProgressTimer() {
        if (this.progressTimer) {
            clearInterval(this.progressTimer);
            this.progressTimer = null;
        }
    }

    destroy() {
        this.stopCurrentPlayback();
        this.releaseWakeLock();
        if (this.boundVisibilityHandler && typeof document !== 'undefined') {
            document.removeEventListener('visibilitychange', this.boundVisibilityHandler);
            this.boundVisibilityHandler = null;
        }
        if (this.audioContext && this.audioContext.state !== 'closed') {
            this.audioContext.close().catch(() => {});
        }
        this.audioContext = null;
        this.synth = null;
        this.sequencer = null;
    }
}
