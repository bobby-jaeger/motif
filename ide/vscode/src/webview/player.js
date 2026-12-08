import { WorkletSynthesizer, Sequencer } from 'spessasynth_lib';

/**
 * Inspects a Standard MIDI File buffer and returns true if it is a valid SMF
 * whose tracks all have 0 total ticks (e.g., an empty or rest-only Motif target).
 * SpessaSynth skips loading 0-duration MIDIs without replacing the previous song
 * or emitting `songChange`, so the player must handle them before calling
 * `loadNewSongList`.
 */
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
                offset++; // meta event type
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

export class WebviewPlayer {
    constructor() {
        this.audioContext = null;
        this.synth = null;
        this.sequencer = null;
        this.gainNode = null;
        this.vscode = typeof acquireVsCodeApi !== 'undefined' ? acquireVsCodeApi() : null;

        this.debugPlayback = false;
        this.isPlaying = false;
        this.hasFinished = false;
        this.hasLoadedSong = false;
        this.isLooping = false;
        this.currentDuration = 0;
        this.currentTargetName = null;
        this.pendingMidi = null;
        this.pendingAutoPlay = false;
        this.pendingSongLoads = 0;
        this.pendingResumeHandler = null;
        this.soundFontLoaded = false;
        this.isLoadingSoundFont = false;
        this.progressTimer = null;
        this.isDraggingScrubber = false;

        this.initializeUI();
        this.initializeMessageListeners();

        if (this.vscode) {
            this.vscode.postMessage({ command: 'ready' });
        }
    }

    debugLog(...args) {
        if (this.debugPlayback) {
            console.log(...args);
        }
    }

    initializeUI() {
        this.playBtn = document.getElementById('play-btn');
        this.playIcon = document.getElementById('play-icon');
        this.pauseIcon = document.getElementById('pause-icon');
        this.restartBtn = document.getElementById('restart-btn');
        this.loopBtn = document.getElementById('loop-btn');
        this.scrubber = document.getElementById('scrubber');
        this.timeText = document.getElementById('time-text');
        this.speedSlider = document.getElementById('speed-slider');
        this.speedVal = document.getElementById('speed-val');
        this.volumeSlider = document.getElementById('volume-slider');
        this.volumeVal = document.getElementById('volume-val');
        this.statusDot = document.getElementById('status-dot');
        this.statusText = document.getElementById('status-text');

        this.setControlsEnabled(false);

        this.playBtn.addEventListener('click', () => this.togglePlay());
        this.restartBtn.addEventListener('click', () => this.restart());
        this.loopBtn.addEventListener('click', () => this.toggleLoop());

        this.scrubber.addEventListener('input', () => this.onScrubberInput());
        this.speedSlider.addEventListener('input', () => this.onSpeedChange());
        this.volumeSlider.addEventListener('input', () => this.onVolumeChange());

        // Track scrubber dragging state to prevent timer fighting user inputs
        const stopDragging = () => { this.isDraggingScrubber = false; };
        this.scrubber.addEventListener('mousedown', () => { this.isDraggingScrubber = true; });
        this.scrubber.addEventListener('touchstart', () => { this.isDraggingScrubber = true; });
        window.addEventListener('mouseup', stopDragging);
        window.addEventListener('touchend', stopDragging);
        window.addEventListener('pointerup', stopDragging);
        window.addEventListener('pointercancel', stopDragging);
    }

    setStatus(text, isPlaying = false) {
        this.statusText.textContent = text;
        if (this.statusDot) {
            this.statusDot.classList.toggle('playing', Boolean(isPlaying));
        }
    }

    setPlaybackStatus(state) {
        const target = this.currentTargetName;
        switch (state) {
            case 'playing':
                this.setStatus(target ? `Playing: ${target}` : 'Playing', true);
                break;
            case 'paused':
                this.setStatus(target ? `Paused: ${target}` : 'Paused', false);
                break;
            case 'finished':
                this.setStatus(target ? `Finished: ${target}` : 'Finished', false);
                break;
            case 'stopped':
                this.setStatus('Stopped', false);
                break;
        }
    }

    setControlsEnabled(enabled) {
        this.playBtn.disabled = !enabled;
        this.restartBtn.disabled = !enabled;
        this.loopBtn.disabled = !enabled;
        this.scrubber.disabled = !enabled;
        this.speedSlider.disabled = !enabled;
        this.volumeSlider.disabled = !enabled;
    }

    initializeMessageListeners() {
        window.addEventListener('message', async (event) => {
            const message = event.data;
            switch (message.command) {
                case 'init':
                    this.debugPlayback = Boolean(message.debugPlayback);
                    this.setStatus('Initializing Audio Engine...');
                    await this.initAudioEngine(message.workletUrl, message.soundFontUrl);
                    break;
                case 'setDebugPlayback':
                    this.debugPlayback = Boolean(message.enabled);
                    this.debugLog('Webview playback debug logging enabled');
                    break;
                case 'play': {
                    const bytes = message.midiBytes instanceof Uint8Array
                        ? message.midiBytes
                        : new Uint8Array(message.midiBytes);
                    const buffer = (bytes.byteOffset === 0 && bytes.byteLength === bytes.buffer.byteLength)
                        ? bytes.buffer
                        : bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
                    if (!this.sequencer) {
                        this.pendingMidi = { buffer, targetName: message.targetName };
                        this.setStatus('Audio engine loading... playback will start automatically.');
                        return;
                    }
                    this.loadAndPlayMIDI(buffer, message.targetName);
                    break;
                }
                case 'setSoundFont':
                    this.soundFontUrl = message.uri;
                    if (this.synth && this.audioContext && this.audioContext.state === 'running') {
                        this.setStatus('Loading alternative SoundFont...');
                        await this.loadSoundFont(message.uri);
                    } else {
                        this.soundFontLoaded = false;
                    }
                    break;
            }
        });
    }

    async initAudioEngine(workletUrl, soundFontUrl) {
        try {
            if (this.audioContext) return;

            this.setStatus('Starting Audio Context...');
            this.audioContext = new (window.AudioContext || window.webkitAudioContext)();

            // Load worklet using Blob URL pattern
            this.setStatus('Fetching AudioWorklet script...');
            const response = await fetch(workletUrl);
            if (!response.ok) {
                throw new Error(`Failed to fetch AudioWorklet script: HTTP ${response.status} ${response.statusText || ''}`.trim());
            }
            const scriptText = await response.text();

            this.setStatus('Registering AudioWorklet module...');
            const blob = new Blob([scriptText], { type: 'application/javascript; charset=utf-8' });
            const blobUrl = URL.createObjectURL(blob);
            await this.audioContext.audioWorklet.addModule(blobUrl);
            URL.revokeObjectURL(blobUrl);

            this.gainNode = this.audioContext.createGain();
            this.gainNode.gain.value = parseFloat(this.volumeSlider.value);
            this.gainNode.connect(this.audioContext.destination);

            this.setStatus('Creating Synthesizer...');
            this.synth = new WorkletSynthesizer(this.audioContext);
            this.synth.connect(this.gainNode);

            this.soundFontUrl = soundFontUrl;

            // Load SoundFont only if the context is already running
            if (this.audioContext.state === 'running') {
                this.loadSoundFont(this.soundFontUrl).catch(e => console.error(e));
            }

            this.setStatus('Creating Sequencer...');
            this.sequencer = new Sequencer(this.synth);

            this.sequencer.eventHandler.addEvent('timeChange', 'player-time', (time) => {
                this.updateProgress(time);
            });
            this.sequencer.eventHandler.addEvent('songEnded', 'player-ended', () => {
                if (this.sequencer.isLoading || this.pendingSongLoads > 0) {
                    this.debugLog('Ignoring songEnded while loading a new song');
                    return;
                }
                if (this.isLooping) {
                    this.debugLog('Looping: restarting playback');
                    this.sequencer.currentTime = 0;
                    this.sequencer.play();
                    this.isPlaying = true;
                    this.hasFinished = false;
                    this.updatePlayBtnUI();
                    this.setPlaybackStatus('playing');
                } else {
                    this.isPlaying = false;
                    this.hasFinished = true;
                    this.updatePlayBtnUI();
                    this.stopProgressTimer();
                    this.updateProgress(this.currentDuration);
                    this.setPlaybackStatus('finished');
                }
            });
            this.sequencer.eventHandler.addEvent('songChange', 'player-song-change', (midiData) => {
                this.debugLog('Sequencer songChange event fired! duration =', this.sequencer.duration);
                if (this.pendingSongLoads > 0) {
                    this.pendingSongLoads -= 1;
                }
                if (this.pendingSongLoads > 0) {
                    this.debugLog('Ignoring superseded songChange while a newer song is loading');
                    return;
                }
                this.currentDuration = this.sequencer.duration;
                if (this.pendingAutoPlay) {
                    this.pendingAutoPlay = false;
                    this.hasLoadedSong = true;
                    this.hasFinished = false;
                    this.isPlaying = true;
                    this.sequencer.currentTime = 0;
                    this.sequencer.play();
                    this.updatePlayBtnUI();
                    this.startProgressTimer();
                    this.updateProgress(0);
                    this.setPlaybackStatus('playing');
                } else {
                    this.updateProgress(this.sequencer.currentTime);
                }
            });
            this.sequencer.eventHandler.addEvent('midiError', 'player-error', (err) => {
                console.error('Sequencer MIDI error:', err);
                if (this.pendingSongLoads > 0) {
                    this.pendingSongLoads -= 1;
                }
                this.pendingAutoPlay = false;
                this.isPlaying = false;
                this.stopProgressTimer();
                this.updatePlayBtnUI();
                this.setStatus('MIDI Error: ' + err.message);
            });

            this.setControlsEnabled(true);
            this.setStatus('Ready');

            if (this.pendingMidi) {
                this.debugLog('Playing pending MIDI queued on load');
                const queued = this.pendingMidi;
                this.pendingMidi = null;
                this.loadAndPlayMIDI(queued.buffer, queued.targetName);
            }
        } catch (e) {
            console.error('Audio initialization error:', e);
            this.setStatus('Error: ' + e.message);
        }
    }

    async loadSoundFont(url) {
        this.isLoadingSoundFont = true;
        this.soundFontLoaded = false;
        try {
            this.setControlsEnabled(false);
            this.debugLog('loadSoundFont: fetching soundfont from', url);
            this.setStatus('Fetching SoundFont...');
            const sfResponse = await fetch(url);
            if (!sfResponse.ok) {
                throw new Error(`Failed to fetch SoundFont: HTTP ${sfResponse.status} ${sfResponse.statusText || ''}`.trim());
            }

            this.debugLog('loadSoundFont: soundfont fetched, reading arrayBuffer...');
            this.setStatus('Reading SoundFont binary data...');
            const soundFontBuffer = await sfResponse.arrayBuffer();
            this.debugLog('loadSoundFont: arrayBuffer read, size =', soundFontBuffer.byteLength);

            // Clear previous soundfonts if any
            if (this.synth && this.synth.soundBankManager.soundBankList.length > 0) {
                this.debugLog('loadSoundFont: clearing previous sound bank');
                this.setStatus('Removing old SoundFont...');
                const prevId = this.synth.soundBankManager.soundBankList[0].id;
                await this.synth.soundBankManager.deleteSoundBank(prevId);
            }

            this.debugLog('loadSoundFont: waiting for synth to be ready...');
            this.setStatus('Awaiting Synthesizer ready state...');
            await this.synth.isReady;
            this.debugLog('loadSoundFont: synth is ready, now loading sound bank into synth...');

            this.setStatus('Loading SoundFont into Synthesizer...');
            await this.synth.soundBankManager.addSoundBank(soundFontBuffer, 'default');
            this.debugLog('SoundFont loaded successfully into synthesizer');
            this.soundFontLoaded = true;
            this.isLoadingSoundFont = false;
            this.setControlsEnabled(true);
            this.setStatus('SoundFont loaded');

            if (this.pendingMidi) {
                this.debugLog('Playing queued MIDI after SoundFont loaded');
                const queued = this.pendingMidi;
                this.pendingMidi = null;
                this.loadAndPlayMIDI(queued.buffer, queued.targetName);
            }
        } catch (e) {
            this.isLoadingSoundFont = false;
            this.setControlsEnabled(true);
            console.error('SoundFont loading error:', e);
            this.setStatus('Error loading SoundFont: ' + e.message);
            throw e;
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
        this.updatePlayBtnUI();
        this.updateProgress(0);
        if (this.statusDot) {
            this.statusDot.classList.remove('playing');
        }
    }

    loadAndPlayMIDI(buffer, targetName) {
        try {
            this.debugLog('loadAndPlayMIDI called for target:', targetName);
            this.debugLog('loadAndPlayMIDI: buffer type =', typeof buffer, 'is ArrayBuffer =', buffer instanceof ArrayBuffer);
            if (buffer) {
                this.debugLog('loadAndPlayMIDI: buffer byteLength =', buffer.byteLength);
                if (buffer.byteLength >= 4) {
                    const view = new DataView(buffer);
                    const head = String.fromCharCode(view.getUint8(0), view.getUint8(1), view.getUint8(2), view.getUint8(3));
                    this.debugLog('loadAndPlayMIDI: buffer header ASCII =', head);
                }
            }

            // Cleanly stop/reset any active or lingering playback before loading the new song
            if (this.isPlaying || this.hasLoadedSong || this.pendingSongLoads > 0) {
                this.stopCurrentPlayback();
            }

            // Resume context if suspended (requires user gesture)
            if (this.audioContext && this.audioContext.state === 'suspended') {
                this.pendingMidi = { buffer, targetName };
                this.setStatus('Playback ready. Click anywhere on this panel to play!');

                if (!this.pendingResumeHandler) {
                    this.pendingResumeHandler = () => {
                        this.pendingResumeHandler = null;
                        this.audioContext.resume().then(() => {
                            this.debugLog('AudioContext resumed via click');
                            if (!this.soundFontLoaded && !this.isLoadingSoundFont) {
                                this.loadSoundFont(this.soundFontUrl).catch(e => console.error(e));
                            }
                            const queued = this.pendingMidi;
                            this.pendingMidi = null;
                            if (queued) {
                                this.loadAndPlayMIDI(queued.buffer, queued.targetName);
                            }
                        }).catch(err => {
                            console.error('Failed to resume context:', err);
                        });
                    };
                    document.addEventListener('click', this.pendingResumeHandler, { once: true });
                }
                return;
            }

            // Wait for SoundFont to be loaded
            if (!this.soundFontLoaded) {
                this.pendingMidi = { buffer, targetName };
                this.setStatus('Loading SoundFont... playback will start automatically.');
                this.debugLog('Playback queued: waiting for SoundFont to finish loading.');
                return;
            }

            // Guard against 0-duration MIDI files (e.g., `empty = []` or rest-only targets):
            // SpessaSynth ignores 0-duration loads without clearing the previously loaded song,
            // so handle them cleanly here instead of replaying stale audio.
            if (isZeroDurationMidi(buffer)) {
                this.currentTargetName = targetName || null;
                this.hasLoadedSong = false;
                this.hasFinished = false;
                this.isPlaying = false;
                this.currentDuration = 0;
                this.updatePlayBtnUI();
                this.updateProgress(0);
                this.setStatus(this.currentTargetName ? `Nothing to play: ${this.currentTargetName}` : 'Nothing to play', false);
                this.debugLog('Skipped playback for 0-duration MIDI target:', targetName);
                return;
            }

            this.setStatus('Loading MIDI...');
            this.currentTargetName = targetName || null;

            // Start playback once `songChange` fires from the AudioWorklet rather than
            // synchronously here: any `pause()` queued by `stopCurrentPlayback()` is processed
            // and acknowledged by the worklet strictly before `songChange`, preventing its async
            // pause reply from clobbering `sequencer.pausedTime` after `play()`.
            this.pendingAutoPlay = true;
            this.pendingSongLoads += 1;

            this.debugLog('loadAndPlayMIDI: loading song into sequencer...');
            this.sequencer.loadNewSongList([{ binary: buffer, fileName: 'song.mid' }]);

            // Set speed and loop mode (position and play() happen in songChange)
            this.sequencer.playbackRate = parseFloat(this.speedSlider.value);
            this.sequencer.loopCount = this.isLooping ? -1 : 0;
        } catch (e) {
            this.pendingAutoPlay = false;
            this.isPlaying = false;
            this.stopProgressTimer();
            this.updatePlayBtnUI();
            console.error('MIDI loading error:', e);
            this.setStatus('Error playing MIDI: ' + e.message);
        }
    }

    togglePlay() {
        if (!this.sequencer || !this.hasLoadedSong) return;

        if (this.audioContext && this.audioContext.state === 'suspended') {
            this.audioContext.resume().then(() => {
                if (!this.soundFontLoaded && !this.isLoadingSoundFont) {
                    this.loadSoundFont(this.soundFontUrl).catch(e => console.error(e));
                }
                this._togglePlaybackState();
            }).catch(err => {
                console.error('Failed to resume context on play button click:', err);
            });
            return;
        }

        this._togglePlaybackState();
    }

    _togglePlaybackState() {
        if (this.isPlaying) {
            this.sequencer.pause();
            this.isPlaying = false;
            this.stopProgressTimer();
            this.setPlaybackStatus('paused');
        } else {
            if (this.hasFinished || this.sequencer.isFinished) {
                this.sequencer.currentTime = 0;
                this.updateProgress(0);
                this.hasFinished = false;
            }
            this.sequencer.play();
            this.isPlaying = true;
            this.startProgressTimer();
            this.setPlaybackStatus('playing');
        }
        this.updatePlayBtnUI();
    }

    updatePlayBtnUI() {
        if (this.isPlaying) {
            this.playIcon.classList.add('hidden');
            this.pauseIcon.classList.remove('hidden');
            this.playBtn.title = 'Pause';
        } else {
            this.playIcon.classList.remove('hidden');
            this.pauseIcon.classList.add('hidden');
            this.playBtn.title = 'Play';
        }
    }

    restart() {
        if (!this.sequencer || !this.hasLoadedSong) return;
        this.sequencer.currentTime = 0;
        this.hasFinished = false;
        this.updateProgress(0);
        if (!this.isPlaying) {
            this.setPlaybackStatus('paused');
        }
    }

    toggleLoop() {
        this.isLooping = !this.isLooping;
        if (this.sequencer) {
            this.sequencer.loopCount = this.isLooping ? -1 : 0;
        }
        if (this.isLooping) {
            this.loopBtn.classList.add('active');
            this.loopBtn.title = 'Disable Loop';
        } else {
            this.loopBtn.classList.remove('active');
            this.loopBtn.title = 'Enable Loop';
        }
    }

    onScrubberInput() {
        if (!this.sequencer || this.currentDuration === 0) return;
        const targetTime = (parseFloat(this.scrubber.value) / 100) * this.currentDuration;
        this.sequencer.currentTime = targetTime;
        if (this.hasFinished && targetTime < this.currentDuration) {
            this.hasFinished = false;
            if (!this.isPlaying) {
                this.setPlaybackStatus('paused');
            }
        }
        this.updateProgress(targetTime);
    }

    onSpeedChange() {
        const rate = parseFloat(this.speedSlider.value);
        this.speedVal.textContent = Math.round(rate * 100) + '%';
        if (this.sequencer) {
            this.sequencer.playbackRate = rate;
        }
    }

    onVolumeChange() {
        const vol = parseFloat(this.volumeSlider.value);
        this.volumeVal.textContent = Math.round(vol * 100) + '%';
        if (this.gainNode) {
            this.gainNode.gain.value = vol;
        }
    }

    formatTime(seconds) {
        if (isNaN(seconds) || seconds < 0) return '0:00';
        const mins = Math.floor(seconds / 60);
        const secs = Math.floor(seconds % 60);
        return `${mins}:${secs.toString().padStart(2, '0')}`;
    }

    updateProgress(currentTime) {
        const duration = this.hasLoadedSong
            ? (this.currentDuration || (this.sequencer ? this.sequencer.duration : 0))
            : 0;

        this.timeText.textContent = `${this.formatTime(currentTime)} / ${this.formatTime(duration)}`;

        if (duration > 0) {
            this.scrubber.value = ((currentTime / duration) * 100).toFixed(1);
        } else {
            this.scrubber.value = 0;
        }
    }

    startProgressTimer() {
        this.stopProgressTimer();
        this.progressTimer = setInterval(() => {
            if (this.sequencer && this.isPlaying && !this.isDraggingScrubber) {
                this.updateProgress(this.sequencer.currentTime);
            }
        }, 30);
    }

    stopProgressTimer() {
        if (this.progressTimer) {
            clearInterval(this.progressTimer);
            this.progressTimer = null;
        }
    }
}

document.addEventListener('DOMContentLoaded', () => {
    window.player = new WebviewPlayer();
});
