<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useData } from 'vitepress';
import { PLAYGROUND_EXAMPLES, getExampleById } from '../../../../src/playground/examples.js';
import { decodeHash, encodeCodeToHash } from '../../../../src/playground/share.js';
import { getSoundFontPresets } from '../../../../src/playground/soundfontPresets.js';

const SOUNDFONT_PREF_KEY = 'motif_playground_soundfont';

const { isDark } = useData();
const baseUrl = import.meta.env.BASE_URL || '/motif/';
const sfPresets = getSoundFontPresets(baseUrl);

const editorHost = ref(null);
const fileInput = ref(null);
const mtfFileInput = ref(null);
const audioInfoWrap = ref(null);
const showAudioInfo = ref(false);
const soundFontConsentEl = ref(null);
const scrubberInputEl = ref(null);
const timeDisplayEl = ref(null);

const selectedExampleId = ref('starter');
const loadedSourceFileName = ref('');
const selectedTarget = ref('');
const selectedSfChoice = ref('');

const compilerStatus = ref('loading-pyodide');
const compilerStatusText = ref('Initializing Motif compiler...');
const analysis = ref({ definitions: [], metadata: {}, default_target: null, scales: null, pitch_offsets: null });
const diagnostics = ref([]);
const compileErrors = ref([]);

const activeTab = ref('problems');
const textOutput = ref('');
const compiledSummary = ref(null);
const lastMidiBytes = ref(null);
const lastCompiledTarget = ref('');

const cachedPresetIds = ref(new Set());
const loadedSoundFontId = ref(null);
const loadedSoundFontLabel = ref('');
const isLoadingSoundFont = ref(false);
const downloadProgress = ref(null);
const awaitingSoundFontConsent = ref(false);
const pendingPlayAfterSoundFont = ref(null);

const isPlaying = ref(false);
const hasLoadedSong = ref(false);
const isLooping = ref(false);
const playbackRate = ref(1);
const volume = ref(0.7);
const audioStatusText = ref('Idle');
const shareFeedback = ref('');
const isCompiling = ref(false);

let editorAdapter = null;
let compilerClient = null;
let audioEngine = null;
let checkDebounceTimer = null;
let latestCheckSeq = 0;
let lastTimeLabel = '0:00 / 0:00';

const variableTargets = computed(() =>
    (analysis.value.definitions || []).filter((d) => d.type === 'variable').map((d) => d.name),
);

const effectiveDefaultTarget = computed(() => analysis.value.default_target || '');

const allProblems = computed(() => {
    const merged = [...diagnostics.value, ...compileErrors.value];
    const unique = [];
    const seen = new Set();
    for (const item of merged) {
        const key = `${item.severity}:${item.message}:${item.line}:${item.column}`;
        if (!seen.has(key)) {
            seen.add(key);
            unique.push(item);
        }
    }
    return unique;
});

const errorCount = computed(() => allProblems.value.filter((d) => d.severity !== 'warning').length);

const activeMetadataSummary = computed(() => {
    const meta = analysis.value.metadata || {};
    const parts = [];
    if (meta.key) parts.push(`${meta.key} ${meta.scale || 'major'}`);
    else if (meta.scale) parts.push(meta.scale);
    if (meta.tempo) parts.push(`${meta.tempo} BPM`);
    return parts.join(' · ') || 'C major · 120 BPM (default)';
});

const progressPercent = computed(() => {
    if (!downloadProgress.value || !downloadProgress.value.total) return 0;
    return Math.min(100, Math.round((downloadProgress.value.loaded / downloadProgress.value.total) * 100));
});

function updatePlaybackClock(time, dur) {
    const pct = Number.isFinite(time) && Number.isFinite(dur) && dur > 0
        ? Math.min(100, Math.max(0, (time / dur) * 100))
        : 0;
    if (scrubberInputEl.value) {
        scrubberInputEl.value.value = String(pct);
    }
    const label = `${formatTime(time)} / ${formatTime(dur)}`;
    if (label !== lastTimeLabel && timeDisplayEl.value) {
        timeDisplayEl.value.textContent = label;
        lastTimeLabel = label;
    }
}

function formatTime(secs) {
    if (!Number.isFinite(secs) || secs < 0) return '0:00';
    const m = Math.floor(secs / 60);
    const s = Math.floor(secs % 60);
    return `${m}:${String(s).padStart(2, '0')}`;
}

function formatMb(bytes) {
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

async function runLiveCheck(code) {
    if (!compilerClient || compilerStatus.value === 'error') return;
    const seq = ++latestCheckSeq;
    try {
        const res = await compilerClient.check(code);
        if (seq !== latestCheckSeq) return;
        diagnostics.value = res.diagnostics || [];
        compileErrors.value = [];
        analysis.value = {
            definitions: res.definitions || [],
            metadata: res.metadata || {},
            default_target: res.default_target || null,
            scales: res.scales || null,
            pitch_offsets: res.pitch_offsets || null,
        };
        if (selectedTarget.value && !variableTargets.value.includes(selectedTarget.value)) {
            selectedTarget.value = '';
        }
        editorAdapter?.setDiagnostics(diagnostics.value);
    } catch {
        // Worker error status is reported via onStatus
    }
}

function scheduleCheck(code) {
    clearTimeout(checkDebounceTimer);
    checkDebounceTimer = setTimeout(() => {
        runLiveCheck(code);
    }, 320);
}

async function ensureSoundFontAndPlay(midiBytes, targetLabel) {
    if (!audioEngine) return;

    if (audioEngine.loadedSoundFontId) {
        await audioEngine.playMidi(midiBytes, targetLabel);
        return;
    }

    const cached = await audioEngine.getCachedPresetIds();
    cachedPresetIds.value = cached;
    const savedPref = localStorage.getItem(SOUNDFONT_PREF_KEY);

    if (savedPref && cached.has(savedPref)) {
        selectedSfChoice.value = savedPref;
        await loadSoundFontById(savedPref);
        if (audioEngine.loadedSoundFontId) {
            await audioEngine.playMidi(midiBytes, targetLabel);
        }
        return;
    }

    pendingPlayAfterSoundFont.value = { midiBytes, targetLabel };
    awaitingSoundFontConsent.value = true;
    audioStatusText.value = 'Compiled: choose a SoundFont below to play audio.';
    await scrollSoundFontConsentIntoView();
}

async function scrollSoundFontConsentIntoView() {
    await nextTick();
    const el = soundFontConsentEl.value;
    if (!el || typeof el.getBoundingClientRect !== 'function') return;
    const rect = el.getBoundingClientRect();
    const viewportHeight = window.innerHeight || document.documentElement.clientHeight;
    const isFullyVisible = rect.top >= 72 && rect.bottom <= viewportHeight - 16;
    if (!isFullyVisible) {
        el.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
}

async function loadSoundFontById(presetId) {
    if (!audioEngine || isLoadingSoundFont.value) return;
    downloadProgress.value = { loaded: 0, total: 0 };
    awaitingSoundFontConsent.value = false;
    try {
        await audioEngine.loadPresetSoundFont(presetId, (prog) => {
            downloadProgress.value = prog;
        });
        selectedSfChoice.value = presetId;
        localStorage.setItem(SOUNDFONT_PREF_KEY, presetId);
        cachedPresetIds.value = await audioEngine.getCachedPresetIds();

        if (pendingPlayAfterSoundFont.value) {
            const pending = pendingPlayAfterSoundFont.value;
            pendingPlayAfterSoundFont.value = null;
            await audioEngine.playMidi(pending.midiBytes, pending.targetLabel);
        }
    } catch (err) {
        audioStatusText.value = `SoundFont load error: ${err?.message || err}`;
    } finally {
        downloadProgress.value = null;
    }
}

async function onChooseCustomSoundFont(event) {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file || !audioEngine) return;
    awaitingSoundFontConsent.value = false;
    try {
        await audioEngine.loadCustomSoundFont(file);
        selectedSfChoice.value = 'custom-loaded';
        if (pendingPlayAfterSoundFont.value) {
            const pending = pendingPlayAfterSoundFont.value;
            pendingPlayAfterSoundFont.value = null;
            await audioEngine.playMidi(pending.midiBytes, pending.targetLabel);
        }
    } catch (err) {
        audioStatusText.value = `SoundFont load error: ${err?.message || err}`;
    }
}

async function onSoundFontSelectChange(event) {
    const value = event.target.value;
    if (!value) return;
    if (value === 'load-custom') {
        event.target.value = selectedSfChoice.value || '';
        fileInput.value?.click();
        return;
    }
    if (value === 'custom-loaded') {
        return;
    }
    await loadSoundFontById(value);
}

async function compileAndPlay() {
    if (!compilerClient || !editorAdapter || isCompiling.value) return;
    isCompiling.value = true;
    compileErrors.value = [];
    try {
        const code = editorAdapter.getValue();
        const target = selectedTarget.value || '';
        const res = await compilerClient.compile(code, target);
        if (!res.ok) {
            compileErrors.value = res.diagnostics || [];
            editorAdapter.setDiagnostics(allProblems.value);
            activeTab.value = 'problems';
            audioStatusText.value = 'Compilation failed: see Problems.';
            return;
        }

        const label = target || effectiveDefaultTarget.value || 'main';
        lastMidiBytes.value = res.midiBytes;
        lastCompiledTarget.value = label;
        textOutput.value = res.textOutput || '';
        compiledSummary.value = {
            events: res.eventCount,
            beats: res.durationFraction,
            target: label,
        };
        if (res.warnings?.length) {
            compileErrors.value = res.warnings;
            editorAdapter.setDiagnostics(allProblems.value);
        }

        await ensureSoundFontAndPlay(res.midiBytes, label);
    } catch (err) {
        audioStatusText.value = `Error: ${err?.message || err}`;
    } finally {
        isCompiling.value = false;
    }
}

async function downloadMidi() {
    if (!compilerClient || !editorAdapter) return;
    compileErrors.value = [];
    const target = selectedTarget.value || '';
    const res = await compilerClient.compile(editorAdapter.getValue(), target);
    if (!res.ok) {
        compileErrors.value = res.diagnostics || [];
        editorAdapter.setDiagnostics(allProblems.value);
        activeTab.value = 'problems';
        audioStatusText.value = 'Compilation failed: see Problems.';
        return;
    }

    const label = target || effectiveDefaultTarget.value || 'motif';
    lastMidiBytes.value = res.midiBytes;
    lastCompiledTarget.value = label;
    textOutput.value = res.textOutput || '';
    compiledSummary.value = {
        events: res.eventCount,
        beats: res.durationFraction,
        target: label,
    };
    if (res.warnings?.length) {
        compileErrors.value = res.warnings;
        editorAdapter.setDiagnostics(allProblems.value);
    }

    const blob = new Blob([res.midiBytes], { type: 'audio/midi' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${label}.mid`;
    a.click();
    URL.revokeObjectURL(url);
}

function downloadSource() {
    if (!editorAdapter) return;
    const blob = new Blob([editorAdapter.getValue()], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    let fileName;
    if (selectedExampleId.value === 'local-file' && loadedSourceFileName.value) {
        fileName = loadedSourceFileName.value.toLowerCase().endsWith('.mtf')
            ? loadedSourceFileName.value
            : `${loadedSourceFileName.value}.mtf`;
    } else if (selectedExampleId.value === 'custom') {
        fileName = 'composition.mtf';
    } else {
        fileName = `${selectedExampleId.value}.mtf`;
    }
    a.download = fileName;
    a.click();
    URL.revokeObjectURL(url);
}

async function copyShareLink() {
    if (!editorAdapter) return;
    const hash = await encodeCodeToHash(editorAdapter.getValue(), selectedTarget.value || '');
    const shareUrl = `${window.location.origin}${window.location.pathname}${hash}`;
    window.history.replaceState(null, '', hash);
    try {
        await navigator.clipboard.writeText(shareUrl);
        shareFeedback.value = 'Copied!';
    } catch {
        shareFeedback.value = 'URL updated';
    }
    setTimeout(() => {
        shareFeedback.value = '';
    }, 2000);
}

async function onChooseLocalMtf(event) {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file || !editorAdapter) return;
    try {
        const text = await file.text();
        loadedSourceFileName.value = file.name;
        selectedExampleId.value = 'local-file';
        selectedTarget.value = '';
        lastMidiBytes.value = null;
        editorAdapter.setValue(text);
        await runLiveCheck(text);
    } catch (err) {
        audioStatusText.value = `File load error: ${err?.message || err}`;
    }
}

function onSelectExample(event) {
    const id = event.target.value;
    if (id === 'load-local') {
        event.target.value = selectedExampleId.value;
        mtfFileInput.value?.click();
        return;
    }
    selectedExampleId.value = id;
    if (id === 'custom' || id === 'local-file') return;
    const ex = getExampleById(id);
    if (editorAdapter && ex) {
        loadedSourceFileName.value = '';
        selectedTarget.value = '';
        lastMidiBytes.value = null;
        editorAdapter.setValue(ex.code);
        runLiveCheck(ex.code);
    }
}

function jumpToProblem(diag) {
    if (!editorAdapter || !diag.line) return;
    editorAdapter.goToLocation(diag.line, diag.column || 1);
}

function onScrubberChange(event) {
    const pct = Number(event.target.value);
    audioEngine?.seekFraction(pct / 100);
}

function onSpeedChange(event) {
    const rate = Number(event.target.value);
    playbackRate.value = rate;
    audioEngine?.setPlaybackRate(rate);
}

function onVolumeChange(event) {
    const vol = Number(event.target.value);
    volume.value = vol;
    audioEngine?.setVolume(vol);
}

function togglePlayPause() {
    if (!hasLoadedSong.value) {
        compileAndPlay();
        return;
    }
    audioEngine?.togglePlay();
}

function restartPlayback() {
    audioEngine?.restart();
}

function toggleLoop() {
    audioEngine?.setLoop(!isLooping.value);
}

watch(isDark, (dark) => {
    editorAdapter?.setTheme(dark);
});

watch(selectedTarget, () => {
    lastMidiBytes.value = null;
});

function toggleAudioInfo() {
    showAudioInfo.value = !showAudioInfo.value;
}

function handleDocumentClick(event) {
    if (showAudioInfo.value && audioInfoWrap.value && !audioInfoWrap.value.contains(event.target)) {
        showAudioInfo.value = false;
    }
}

function handleDocumentKeydown(event) {
    if (event.key === 'Escape' && showAudioInfo.value) {
        showAudioInfo.value = false;
    }
}

onMounted(async () => {
    document.addEventListener('click', handleDocumentClick);
    document.addEventListener('keydown', handleDocumentKeydown);
    const [{ createMotifEditor }, { PlaygroundCompilerClient }, { PlaygroundAudioEngine }] = await Promise.all([
        import('../../../../src/playground/editor/codemirrorAdapter.js'),
        import('../../../../src/playground/compilerClient.js'),
        import('../../../../src/playground/audioEngine.js'),
    ]);

    const hashInfo = await decodeHash(window.location.hash);
    let initialCode = PLAYGROUND_EXAMPLES[0].code;
    if (hashInfo.code) {
        initialCode = hashInfo.code;
        selectedExampleId.value = 'custom';
    } else if (hashInfo.example) {
        const ex = getExampleById(hashInfo.example);
        initialCode = ex.code;
        selectedExampleId.value = ex.id;
    }
    if (hashInfo.target) {
        selectedTarget.value = hashInfo.target;
    }

    editorAdapter = createMotifEditor(editorHost.value, {
        initialValue: initialCode,
        isDark: isDark.value,
        onChange: (newCode) => {
            lastMidiBytes.value = null;
            scheduleCheck(newCode);
        },
        onRunShortcut: () => {
            compileAndPlay();
        },
        getAnalysis: () => analysis.value,
    });

    audioEngine = new PlaygroundAudioEngine(baseUrl, {
        onStateChange: (state) => {
            isPlaying.value = state.isPlaying;
            hasLoadedSong.value = state.hasLoadedSong;
            isLooping.value = state.isLooping;
            loadedSoundFontId.value = state.loadedSoundFontId;
            loadedSoundFontLabel.value = state.loadedSoundFontLabel;
            isLoadingSoundFont.value = state.isLoadingSoundFont;
            if (!state.hasLoadedSong) {
                updatePlaybackClock(0, state.duration);
            }
        },
        onTimeUpdate: (time, dur) => {
            updatePlaybackClock(time, dur);
        },
        onStatus: (text) => {
            audioStatusText.value = text;
        },
        onCacheUpdated: async () => {
            cachedPresetIds.value = await audioEngine.getCachedPresetIds();
        },
    });
    audioEngine.setVolume(volume.value);
    audioEngine.setPlaybackRate(playbackRate.value);

    cachedPresetIds.value = await audioEngine.getCachedPresetIds();
    const savedPref = localStorage.getItem(SOUNDFONT_PREF_KEY);
    if (savedPref && cachedPresetIds.value.has(savedPref)) {
        selectedSfChoice.value = savedPref;
    } else if (cachedPresetIds.value.has('generaluser')) {
        selectedSfChoice.value = 'generaluser';
    } else if (cachedPresetIds.value.has('timgm6mb')) {
        selectedSfChoice.value = 'timgm6mb';
    }

    compilerClient = new PlaygroundCompilerClient(baseUrl, (status, detail) => {
        compilerStatus.value = status;
        compilerStatusText.value = detail;
    });

    try {
        await compilerClient.init();
        await runLiveCheck(editorAdapter.getValue());
    } catch (err) {
        compilerStatus.value = 'error';
        compilerStatusText.value = `Failed to initialize compiler: ${err?.message || err}`;
    }
});

onBeforeUnmount(() => {
    document.removeEventListener('click', handleDocumentClick);
    document.removeEventListener('keydown', handleDocumentKeydown);
    clearTimeout(checkDebounceTimer);
    editorAdapter?.destroy();
    compilerClient?.destroy();
    audioEngine?.destroy();
});
</script>

<template>
    <div class="pg-shell">
        <input
            ref="fileInput"
            type="file"
            accept=".sf2,.sf3,.dls"
            class="pg-hidden-input"
            @change="onChooseCustomSoundFont"
        >
        <input
            ref="mtfFileInput"
            type="file"
            accept=".mtf,text/plain"
            class="pg-hidden-input"
            @change="onChooseLocalMtf"
        >

        <header class="pg-toolbar">
            <div class="pg-toolbar-group">
                <label class="pg-field">
                    <span class="pg-field-label">File</span>
                    <select class="pg-select" :value="selectedExampleId" @change="onSelectExample">
                        <option v-if="loadedSourceFileName" value="local-file">
                            Local: {{ loadedSourceFileName }}
                        </option>
                        <option v-if="selectedExampleId === 'custom'" value="custom">Custom Snippet</option>
                        <optgroup label="Examples">
                            <option v-for="ex in PLAYGROUND_EXAMPLES" :key="ex.id" :value="ex.id">
                                {{ ex.label }}
                            </option>
                        </optgroup>
                        <option value="load-local">Load local .mtf file...</option>
                    </select>
                </label>

                <label class="pg-field">
                    <span class="pg-field-label">Target</span>
                    <select v-model="selectedTarget" class="pg-select">
                        <option value="">
                            Auto ({{ effectiveDefaultTarget || 'last' }})
                        </option>
                        <option v-for="name in variableTargets" :key="name" :value="name">
                            {{ name }}
                        </option>
                    </select>
                </label>

                <label class="pg-field">
                    <span class="pg-field-label">SoundFont</span>
                    <select
                        class="pg-select"
                        :value="selectedSfChoice"
                        :disabled="isLoadingSoundFont"
                        @change="onSoundFontSelectChange"
                    >
                        <option value="" disabled>Select SoundFont...</option>
                        <option v-for="sf in sfPresets" :key="sf.id" :value="sf.id">
                            {{ sf.label }} ({{ sf.sizeLabel }}){{ cachedPresetIds.has(sf.id) ? ' · cached' : '' }}
                        </option>
                        <option v-if="loadedSoundFontId?.startsWith('custom:')" value="custom-loaded">
                            Custom: {{ loadedSoundFontLabel }}
                        </option>
                        <option value="load-custom">Load local .sf2 / .sf3...</option>
                    </select>
                </label>
            </div>

            <div class="pg-toolbar-actions">
                <button
                    class="pg-btn pg-btn-primary"
                    :disabled="compilerStatus !== 'ready' || isCompiling"
                    title="Compile and play (Ctrl+Enter / Cmd+Enter)"
                    @click="compileAndPlay"
                >
                    <span v-if="isCompiling">Compiling...</span>
                    <span v-else>▶ Compile &amp; Play</span>
                </button>
                <button
                    class="pg-btn"
                    :disabled="compilerStatus !== 'ready'"
                    title="Compile and download Standard MIDI (.mid)"
                    @click="downloadMidi"
                >
                    Download .mid
                </button>
                <button
                    class="pg-btn"
                    title="Download Motif source (.mtf)"
                    @click="downloadSource"
                >
                    .mtf
                </button>
                <button
                    class="pg-btn"
                    title="Copy shareable URL to clipboard"
                    @click="copyShareLink"
                >
                    {{ shareFeedback || 'Share' }}
                </button>
            </div>
        </header>

        <div class="pg-workspace">
            <section class="pg-editor-pane">
                <div ref="editorHost" class="pg-editor-host" />
                <footer class="pg-status-bar">
                    <span class="pg-status-pill" :data-status="compilerStatus">
                        <span class="pg-dot" />
                        {{ compilerStatusText }}
                    </span>
                    <span class="pg-meta-info">{{ activeMetadataSummary }}</span>
                    <span class="pg-shortcut-hint">Ctrl+Enter to play</span>
                </footer>
            </section>

            <aside class="pg-right-pane">
                <section class="pg-player-card">
                    <div class="pg-player-header">
                        <div class="pg-player-title-wrap">
                            <span class="pg-status-dot" :class="{ playing: isPlaying }" />
                            <span class="pg-player-title">Audio Playback</span>
                            <span ref="audioInfoWrap" class="pg-info-wrap" :class="{ open: showAudioInfo }">
                                <button
                                    type="button"
                                    class="pg-info-btn"
                                    aria-label="Audio playback info"
                                    :aria-expanded="showAudioInfo"
                                    @click.stop="toggleAudioInfo"
                                >
                                    <svg class="pg-info-icon" viewBox="0 0 24 24" aria-hidden="true">
                                        <circle cx="12" cy="12" r="10" fill="none" stroke="currentColor" stroke-width="2" />
                                        <circle cx="12" cy="8" r="1.25" fill="currentColor" />
                                        <line x1="12" y1="11.5" x2="12" y2="16.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" />
                                    </svg>
                                </button>
                                <div class="pg-info-popover" role="tooltip">
                                    <div class="pg-info-popover-card">
                                        Playback powered by
                                        <a
                                            href="https://spessasus.github.io/SpessaSynth/"
                                            target="_blank"
                                            rel="noopener noreferrer"
                                            class="pg-info-link"
                                        >SpessaSynth</a>
                                        - check it out for visualizations and more.
                                    </div>
                                </div>
                            </span>
                        </div>
                        <span class="pg-audio-status">{{ audioStatusText }}</span>
                    </div>

                    <div v-if="awaitingSoundFontConsent && !loadedSoundFontId" ref="soundFontConsentEl" class="pg-sf-consent">
                        <p class="pg-sf-consent-title">
                            Choose a SoundFont to synthesize MIDI in your browser
                        </p>
                        <p class="pg-sf-consent-sub">
                            Downloaded once and cached locally by your browser. Pick lightweight if you are on mobile data.
                        </p>
                        <div class="pg-sf-options">
                            <button
                                v-for="sf in sfPresets"
                                :key="sf.id"
                                class="pg-sf-option"
                                :disabled="isLoadingSoundFont"
                                @click="loadSoundFontById(sf.id)"
                            >
                                <span class="pg-sf-option-name">
                                    {{ sf.label }}
                                    <span class="pg-sf-size">{{ sf.sizeLabel }}</span>
                                </span>
                                <span class="pg-sf-option-desc">{{ sf.description }}</span>
                            </button>
                            <button
                                class="pg-sf-option"
                                :disabled="isLoadingSoundFont"
                                @click="fileInput?.click()"
                            >
                                <span class="pg-sf-option-name">
                                    Use local .sf2 / .sf3 file
                                    <span class="pg-sf-size">0 MB download</span>
                                </span>
                                <span class="pg-sf-option-desc">Load any SoundFont directly from your device</span>
                            </button>
                        </div>
                    </div>

                    <div v-if="isLoadingSoundFont && downloadProgress" class="pg-progress-box">
                        <div class="pg-progress-label">
                            <span>Downloading SoundFont...</span>
                            <span v-if="downloadProgress.total">
                                {{ formatMb(downloadProgress.loaded) }} / {{ formatMb(downloadProgress.total) }} ({{ progressPercent }}%)
                            </span>
                        </div>
                        <div class="pg-progress-track">
                            <div class="pg-progress-fill" :style="{ width: `${progressPercent}%` }" />
                        </div>
                    </div>

                    <div class="pg-scrubber-row">
                        <input
                            ref="scrubberInputEl"
                            type="range"
                            min="0"
                            max="100"
                            step="0.1"
                            class="pg-slider pg-scrubber"
                            value="0"
                            :disabled="!hasLoadedSong"
                            @input="onScrubberChange"
                        >
                        <span ref="timeDisplayEl" class="pg-time">0:00 / 0:00</span>
                    </div>

                    <div class="pg-controls-row">
                        <div class="pg-button-group">
                            <button
                                class="pg-ctrl-btn"
                                :disabled="!hasLoadedSong"
                                title="Restart"
                                @click="restartPlayback"
                            >
                                <svg class="pg-icon" viewBox="0 0 24 24" aria-hidden="true">
                                    <path d="M6 6h2v12H6zm3.5 6l8.5 6V6z" />
                                </svg>
                            </button>
                            <button
                                class="pg-ctrl-btn pg-ctrl-primary"
                                :disabled="!hasLoadedSong && compilerStatus !== 'ready'"
                                :title="isPlaying ? 'Pause' : 'Play'"
                                @click="togglePlayPause"
                            >
                                <svg v-if="isPlaying" class="pg-icon pg-icon-large" viewBox="0 0 24 24" aria-hidden="true">
                                    <path d="M6 19h4V5H6v14zm8-14v14h4V5h-4z" />
                                </svg>
                                <svg v-else class="pg-icon pg-icon-large" viewBox="0 0 24 24" aria-hidden="true">
                                    <path d="M8 5v14l11-7z" />
                                </svg>
                            </button>
                            <button
                                class="pg-ctrl-btn"
                                :class="{ active: isLooping }"
                                :disabled="!hasLoadedSong"
                                :title="isLooping ? 'Disable Loop' : 'Enable Loop'"
                                @click="toggleLoop"
                            >
                                <svg class="pg-icon" viewBox="0 0 24 24" aria-hidden="true">
                                    <path d="M7 7h10v3l4-4-4-4v3H5v6h2V7zm10 10H7v-3l-4 4 4 4v-3h12v-6h-2v4z" />
                                </svg>
                            </button>
                        </div>

                        <div class="pg-sliders-group">
                            <div class="pg-slider-item" title="Volume">
                                <span class="pg-slider-title">Vol</span>
                                <input
                                    type="range"
                                    min="0"
                                    max="1"
                                    step="0.01"
                                    class="pg-slider"
                                    :value="volume"
                                    title="Volume"
                                    @input="onVolumeChange"
                                >
                                <span class="pg-slider-val">{{ Math.round(volume * 100) }}%</span>
                            </div>

                            <div class="pg-slider-item" title="Playback Speed">
                                <span class="pg-slider-title">Speed</span>
                                <input
                                    type="range"
                                    min="0.1"
                                    max="2"
                                    step="0.1"
                                    class="pg-slider"
                                    :value="playbackRate"
                                    title="Playback Speed"
                                    @input="onSpeedChange"
                                >
                                <span class="pg-slider-val">{{ Math.round(playbackRate * 100) }}%</span>
                            </div>
                        </div>
                    </div>
                </section>

                <section class="pg-output-card">
                    <div class="pg-tabs">
                        <button
                            class="pg-tab"
                            :class="{ active: activeTab === 'problems' }"
                            @click="activeTab = 'problems'"
                        >
                            Problems ({{ allProblems.length }})
                        </button>
                        <button
                            class="pg-tab"
                            :class="{ active: activeTab === 'events' }"
                            @click="activeTab = 'events'"
                        >
                            Events Table
                        </button>
                        <span v-if="compiledSummary" class="pg-compiled-meta">
                            {{ compiledSummary.target }} · {{ compiledSummary.events }} events · {{ compiledSummary.beats }} beats
                        </span>
                    </div>

                    <div v-if="activeTab === 'problems'" class="pg-panel-body">
                        <div v-if="allProblems.length === 0" class="pg-empty-ok">
                            No syntax or compiler issues found.
                        </div>
                        <ul v-else class="pg-problem-list">
                            <li
                                v-for="(diag, idx) in allProblems"
                                :key="idx"
                                class="pg-problem-item"
                                :data-severity="diag.severity || 'error'"
                                @click="jumpToProblem(diag)"
                            >
                                <span class="pg-problem-badge">
                                    {{ diag.severity === 'warning' ? 'WARN' : 'ERR' }}
                                </span>
                                <div class="pg-problem-content">
                                    <div class="pg-problem-msg">{{ diag.message }}</div>
                                    <div v-if="diag.line" class="pg-problem-loc">
                                        Line {{ diag.line }}<span v-if="diag.column">, Col {{ diag.column }}</span>
                                    </div>
                                </div>
                            </li>
                        </ul>
                    </div>

                    <div v-else class="pg-panel-body">
                        <div v-if="!textOutput" class="pg-empty-muted">
                            Click <strong>Compile &amp; Play</strong> (or <strong>Ctrl+Enter</strong>) to inspect the compiled event table (<code>motif -f text</code>).
                        </div>
                        <pre v-else class="pg-events-pre">{{ textOutput }}</pre>
                    </div>
                </section>
            </aside>
        </div>
    </div>
</template>

<style scoped>
.pg-shell {
    width: 100%;
    max-width: 1520px;
    margin: 0 auto;
    padding: 16px 20px 24px;
    display: flex;
    flex-direction: column;
    gap: 12px;
}

.pg-hidden-input {
    display: none;
}

.pg-toolbar {
    flex-shrink: 0;
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    padding: 10px 14px;
    border: 1px solid var(--vp-c-divider);
    border-radius: 10px;
    background: var(--vp-c-bg-soft);
}

.pg-toolbar-group,
.pg-toolbar-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
}

.pg-field {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 12.5px;
}

.pg-field-label {
    color: var(--vp-c-text-2);
    font-weight: 600;
}

.pg-select {
    padding: 5px 10px;
    border-radius: 6px;
    border: 1px solid var(--vp-c-divider);
    background: var(--vp-c-bg);
    color: var(--vp-c-text-1);
    font-size: 13px;
    max-width: 240px;
}

.pg-btn {
    padding: 6px 12px;
    border-radius: 6px;
    border: 1px solid var(--vp-c-divider);
    background: var(--vp-c-bg);
    color: var(--vp-c-text-1);
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
    transition: border-color 0.15s, background-color 0.15s;
}

.pg-btn:hover:not(:disabled) {
    border-color: var(--vp-c-brand-1);
}

.pg-btn:disabled {
    opacity: 0.5;
    cursor: not-allowed;
}

.pg-btn-primary {
    background: var(--vp-button-brand-bg);
    border-color: var(--vp-button-brand-bg);
    color: var(--vp-button-brand-text);
}

.pg-btn-primary:hover:not(:disabled) {
    background: var(--vp-button-brand-hover-bg);
    border-color: var(--vp-button-brand-hover-bg);
    color: var(--vp-button-brand-hover-text);
}

.pg-workspace {
    display: grid;
    grid-template-columns: minmax(0, 1.3fr) minmax(340px, 0.9fr);
    gap: 14px;
    min-height: 520px;
}

@media (max-width: 960px) {
    .pg-workspace {
        grid-template-columns: 1fr;
    }
}

.pg-editor-pane {
    display: flex;
    flex-direction: column;
    border: 1px solid var(--vp-c-divider);
    border-radius: 10px;
    overflow: hidden;
    min-height: 460px;
    max-height: 75vh;
    background: var(--vp-c-bg);
}

.pg-editor-host {
    flex: 1;
    min-height: 400px;
    overflow: auto;
}

.pg-status-bar {
    flex-shrink: 0;
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    padding: 6px 12px;
    border-top: 1px solid var(--vp-c-divider);
    background: var(--vp-c-bg-soft);
    font-size: 12px;
    color: var(--vp-c-text-2);
}

.pg-status-pill {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-weight: 500;
}

.pg-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: #eab308;
}

.pg-status-pill[data-status='ready'] .pg-dot {
    background: #22c55e;
}

.pg-status-pill[data-status='error'] .pg-dot {
    background: #ef4444;
}

.pg-right-pane {
    display: flex;
    flex-direction: column;
    gap: 12px;
    max-height: 75vh;
}

.pg-player-card,
.pg-output-card {
    border: 1px solid var(--vp-c-divider);
    border-radius: 10px;
    background: var(--vp-c-bg-soft);
    padding: 12px 14px;
}

.pg-player-card {
    flex-shrink: 0;
}

.pg-output-card {
    flex: 1;
    min-height: 220px;
    display: flex;
    flex-direction: column;
    padding: 0;
    overflow: hidden;
}

@media (min-width: 961px) and (min-height: 600px) {
    .pg-shell {
        flex: 1 1 0;
        min-height: 0;
        padding: 14px 20px;
        overflow: hidden;
    }

    .pg-workspace {
        flex: 1 1 0;
        min-height: 0;
        grid-template-rows: minmax(0, 1fr);
    }

    .pg-editor-pane {
        min-height: 0;
        max-height: none;
        height: 100%;
    }

    .pg-editor-host {
        flex: 1 1 0;
        min-height: 0;
        overflow: hidden;
    }

    .pg-right-pane {
        min-height: 0;
        max-height: none;
        height: 100%;
    }

    .pg-output-card {
        flex: 1 1 0;
        min-height: 0;
    }
}

.pg-player-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    margin-bottom: 12px;
}

.pg-player-title-wrap {
    display: inline-flex;
    align-items: center;
    gap: 7px;
}

.pg-status-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background-color: var(--vp-c-text-3);
    transition: background-color 0.2s, box-shadow 0.2s;
}

.pg-status-dot.playing {
    background-color: var(--vp-c-brand-1);
    box-shadow: 0 0 8px var(--vp-c-brand-1);
}

.pg-player-title {
    font-weight: 700;
    font-size: 13.5px;
}

.pg-info-wrap {
    position: relative;
    display: inline-flex;
    align-items: center;
}

.pg-info-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 20px;
    height: 20px;
    padding: 0;
    border: none;
    border-radius: 50%;
    background: transparent;
    color: var(--vp-c-text-2);
    cursor: pointer;
    transition: color 0.15s ease;
}

.pg-info-btn:hover,
.pg-info-btn:focus-visible,
.pg-info-wrap.open .pg-info-btn {
    color: var(--vp-c-brand-1);
    outline: none;
}

.pg-info-icon {
    width: 15px;
    height: 15px;
}

.pg-info-popover {
    position: absolute;
    top: 100%;
    left: 0;
    padding-top: 6px;
    z-index: 20;
    width: 260px;
    max-width: min(260px, 75vw);
    opacity: 0;
    visibility: hidden;
    pointer-events: none;
    transition: opacity 0.15s ease, visibility 0.15s ease;
}

.pg-info-wrap:hover .pg-info-popover,
.pg-info-wrap:focus-within .pg-info-popover,
.pg-info-wrap.open .pg-info-popover {
    opacity: 1;
    visibility: visible;
    pointer-events: auto;
}

.pg-info-popover-card {
    background: var(--vp-c-bg);
    border: 1px solid var(--vp-c-divider);
    border-radius: 8px;
    padding: 8px 10px;
    font-size: 12px;
    font-weight: 400;
    line-height: 1.45;
    color: var(--vp-c-text-1);
    box-shadow: 0 6px 20px rgba(0, 0, 0, 0.25);
}

.pg-info-link {
    color: var(--vp-c-brand-1);
    font-weight: 600;
    text-decoration: underline;
    text-underline-offset: 2px;
}

.pg-info-link:hover {
    color: var(--vp-c-brand-2);
}

.pg-audio-status {
    font-size: 12px;
    color: var(--vp-c-text-2);
    text-align: right;
}

.pg-sf-consent {
    scroll-margin-top: 80px;
    margin-bottom: 12px;
    padding: 10px 12px;
    border-radius: 8px;
    border: 1px solid var(--vp-c-brand-1);
    background: var(--vp-c-bg);
}

.pg-sf-consent-title {
    margin: 0 0 4px;
    font-size: 13px;
    font-weight: 700;
}

.pg-sf-consent-sub {
    margin: 0 0 10px;
    font-size: 12px;
    color: var(--vp-c-text-2);
}

.pg-sf-options {
    display: flex;
    flex-direction: column;
    gap: 6px;
}

.pg-sf-option {
    text-align: left;
    padding: 8px 10px;
    border-radius: 6px;
    border: 1px solid var(--vp-c-divider);
    background: var(--vp-c-bg-soft);
    cursor: pointer;
    display: flex;
    flex-direction: column;
    gap: 2px;
}

.pg-sf-option:hover:not(:disabled) {
    border-color: var(--vp-c-brand-1);
    background: var(--vp-c-brand-soft);
}

.pg-sf-option-name {
    font-size: 13px;
    font-weight: 600;
    display: flex;
    justify-content: space-between;
    align-items: center;
}

.pg-sf-size {
    font-size: 11.5px;
    font-weight: 600;
    color: var(--vp-c-brand-1);
}

.pg-sf-option-desc {
    font-size: 11.5px;
    color: var(--vp-c-text-2);
}

.pg-progress-box {
    margin-bottom: 10px;
}

.pg-progress-label {
    display: flex;
    justify-content: space-between;
    font-size: 12px;
    color: var(--vp-c-text-2);
    margin-bottom: 4px;
}

.pg-progress-track {
    height: 6px;
    border-radius: 999px;
    background: var(--vp-c-divider);
    overflow: hidden;
}

.pg-progress-fill {
    height: 100%;
    background: var(--vp-c-brand-1);
    transition: width 0.1s linear;
}

.pg-scrubber-row {
    display: flex;
    align-items: center;
    gap: 10px;
    margin-bottom: 12px;
}

.pg-slider {
    -webkit-appearance: none;
    appearance: none;
    width: 100%;
    height: 6px;
    border-radius: 3px;
    background: var(--vp-c-divider);
    outline: none;
    cursor: pointer;
    transition: background 0.2s;
}

.pg-slider::-webkit-slider-thumb {
    -webkit-appearance: none;
    appearance: none;
    width: 14px;
    height: 14px;
    border-radius: 50%;
    background: var(--vp-c-brand-1);
    box-shadow: 0 0 10px var(--vp-c-brand-soft);
    transition: transform 0.1s, background-color 0.2s;
}

.pg-slider::-webkit-slider-thumb:hover {
    transform: scale(1.2);
    background: var(--vp-c-brand-2);
}

.pg-slider::-moz-range-thumb {
    width: 14px;
    height: 14px;
    border: none;
    border-radius: 50%;
    background: var(--vp-c-brand-1);
    box-shadow: 0 0 10px var(--vp-c-brand-soft);
    transition: transform 0.1s, background-color 0.2s;
}

.pg-slider::-moz-range-thumb:hover {
    transform: scale(1.2);
    background: var(--vp-c-brand-2);
}

.pg-slider:disabled {
    cursor: not-allowed;
    opacity: 0.45;
}

.pg-scrubber {
    flex: 1;
}

.pg-time {
    font-family: var(--vp-font-family-mono);
    font-size: 12.5px;
    font-weight: 600;
    color: var(--vp-c-text-2);
    letter-spacing: 0.4px;
    white-space: nowrap;
}

.pg-controls-row {
    display: flex;
    justify-content: center;
    align-items: center;
    gap: 14px;
    flex-wrap: wrap;
}

.pg-button-group {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 10px;
}

.pg-ctrl-btn {
    background: transparent;
    border: 1px solid var(--vp-c-divider);
    border-radius: 8px;
    color: var(--vp-c-text-1);
    padding: 8px;
    cursor: pointer;
    transition: all 0.2s ease;
    display: inline-flex;
    align-items: center;
    justify-content: center;
}

.pg-ctrl-btn:hover:not(:disabled) {
    background: var(--vp-c-bg);
    border-color: var(--vp-c-text-2);
    transform: translateY(-1px);
}

.pg-ctrl-btn:active:not(:disabled) {
    transform: translateY(0);
}

.pg-ctrl-btn:disabled {
    opacity: 0.35;
    cursor: not-allowed;
}

.pg-ctrl-primary {
    background: var(--vp-button-brand-bg);
    border-color: var(--vp-button-brand-bg);
    color: var(--vp-button-brand-text);
    box-shadow: 0 0 12px var(--vp-c-brand-soft);
    border-radius: 50%;
    padding: 12px;
}

.pg-ctrl-primary:hover:not(:disabled) {
    background: var(--vp-button-brand-hover-bg);
    border-color: var(--vp-button-brand-hover-bg);
    color: var(--vp-button-brand-hover-text);
    transform: scale(1.05);
}

.pg-ctrl-primary:active:not(:disabled) {
    transform: scale(0.98);
}

.pg-ctrl-btn.active {
    background: var(--vp-c-brand-soft);
    border-color: var(--vp-c-brand-1);
    color: var(--vp-c-brand-1);
}

.pg-icon {
    width: 18px;
    height: 18px;
    fill: currentColor;
}

.pg-icon-large {
    width: 20px;
    height: 20px;
}

.pg-sliders-group {
    display: flex;
    align-items: center;
    gap: 14px;
    flex: 1 1 210px;
    justify-content: flex-end;
    min-width: 210px;
}

.pg-slider-item {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 12px;
    color: var(--vp-c-text-2);
    flex: 1;
    min-width: 100px;
}

.pg-slider-title {
    font-size: 10px;
    font-weight: 700;
    color: var(--vp-c-text-2);
    text-transform: uppercase;
    letter-spacing: 0.5px;
    user-select: none;
}

.pg-slider-val {
    min-width: 36px;
    text-align: right;
    font-weight: 600;
    font-variant-numeric: tabular-nums;
}

.pg-tabs {
    display: flex;
    align-items: center;
    gap: 4px;
    padding: 8px 10px 0;
    border-bottom: 1px solid var(--vp-c-divider);
    background: var(--vp-c-bg);
}

.pg-tab {
    padding: 6px 10px;
    font-size: 12.5px;
    font-weight: 600;
    border: none;
    background: transparent;
    color: var(--vp-c-text-2);
    cursor: pointer;
    border-bottom: 2px solid transparent;
}

.pg-tab.active {
    color: var(--vp-c-brand-1);
    border-bottom-color: var(--vp-c-brand-1);
}

.pg-compiled-meta {
    margin-left: auto;
    font-size: 11.5px;
    color: var(--vp-c-text-2);
    padding-bottom: 6px;
}

.pg-panel-body {
    flex: 1;
    overflow: auto;
    padding: 10px 12px;
}

.pg-empty-ok {
    color: #16a34a;
    font-size: 13px;
    padding: 6px 0;
}

.pg-empty-muted {
    color: var(--vp-c-text-2);
    font-size: 13px;
    line-height: 1.5;
}

.pg-problem-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 6px;
}

.pg-problem-item {
    display: flex;
    align-items: flex-start;
    gap: 8px;
    padding: 8px 10px;
    border-radius: 6px;
    border: 1px solid var(--vp-c-divider);
    background: var(--vp-c-bg);
    cursor: pointer;
    font-size: 12.5px;
}

.pg-problem-item:hover {
    border-color: var(--vp-c-brand-1);
}

.pg-problem-badge {
    font-size: 10.5px;
    font-weight: 700;
    padding: 1px 6px;
    border-radius: 4px;
    background: rgba(239, 68, 68, 0.16);
    color: #ef4444;
    flex-shrink: 0;
}

.pg-problem-item[data-severity='warning'] .pg-problem-badge {
    background: rgba(234, 179, 8, 0.18);
    color: #ca8a04;
}

.pg-problem-msg {
    color: var(--vp-c-text-1);
}

.pg-problem-loc {
    font-size: 11.5px;
    color: var(--vp-c-text-2);
    margin-top: 2px;
}

.pg-events-pre {
    margin: 0;
    font-family: var(--vp-font-family-mono);
    font-size: 11.5px;
    line-height: 1.45;
    white-space: pre;
    overflow-x: auto;
}
</style>
