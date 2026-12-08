const { analysisCache } = require('./state');
const LANGUAGE_DATA = require('./language_data.json');

const {
    BUILTIN_DOCS,
    BUILTIN_COMPLETIONS,
    METADATA_KEYS,
    DEFAULT_PITCH_OFFSETS,
    DEFAULT_SCALES,
    STDLIB_MODULES
} = LANGUAGE_DATA;

const KEY_NAMES = Object.keys(DEFAULT_PITCH_OFFSETS);
const SCALE_NAMES = Object.keys(DEFAULT_SCALES);

const GM_INSTRUMENT_ENTRIES = LANGUAGE_DATA.GM_INSTRUMENT_ENTRIES.map(entry => {
    const words = entry.displayName.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
    const extra = entry.isDrumKit ? ' drum' : '';
    return Object.assign({}, entry, {
        filterText: `${words}${extra} ${entry.name}`
    });
});

const GM_DRUM_KIT_ENTRIES = GM_INSTRUMENT_ENTRIES.filter(entry => Boolean(entry.isDrumKit));

const GM_INSTRUMENTS = GM_INSTRUMENT_ENTRIES.map(entry => entry.name);

const BUNDLED_STDLIB_FILES = Object.values(STDLIB_MODULES);

function resolveScaleDegree(degStr, key, scale, startOctave, documentUri) {
    let pitchOffsets = DEFAULT_PITCH_OFFSETS;
    let scales = DEFAULT_SCALES;

    if (documentUri) {
        const analysis = analysisCache.get(documentUri.toString());
        if (analysis) {
            if (analysis.pitch_offsets) pitchOffsets = analysis.pitch_offsets;
            if (analysis.scales) scales = analysis.scales;
        }
    }

    const match = degStr.match(/^([1-9][0-9]*)([#b])?(?:@(-?[0-9]+))?$/);
    if (!match) return null;

    const deg = parseInt(match[1], 10);
    const accidental = match[2] || '';
    const explicitOctave = match[3] ? parseInt(match[3], 10) : null;

    const intervals = scales[scale.toLowerCase().replace(/\s+/g, '_')] || scales['major'];
    const N = intervals.length;
    const s = deg - 1;
    const octaveShift = Math.floor(s / N);
    const scaleIndex = s % N;
    let semitones = intervals[scaleIndex] + octaveShift * 12;

    if (accidental === '#') semitones += 1;
    else if (accidental === 'b') semitones -= 1;

    const finalOctave = (explicitOctave !== null) ? explicitOctave : startOctave;
    const keyOffset = pitchOffsets[key] || 0;
    const rootSemitones = (finalOctave + 1) * 12 + keyOffset;
    const totalSemitones = rootSemitones + semitones;

    if (totalSemitones < 0 || totalSemitones > 127) return null;

    const octaveOut = Math.floor(totalSemitones / 12) - 1;
    const pitchNames = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];
    const noteName = pitchNames[totalSemitones % 12];
    return `${noteName}${octaveOut}`;
}

module.exports = {
    BUILTIN_DOCS,
    BUILTIN_COMPLETIONS,
    METADATA_KEYS,
    DEFAULT_PITCH_OFFSETS,
    KEY_NAMES,
    DEFAULT_SCALES,
    SCALE_NAMES,
    GM_INSTRUMENT_ENTRIES,
    GM_DRUM_KIT_ENTRIES,
    GM_INSTRUMENTS,
    STDLIB_MODULES,
    BUNDLED_STDLIB_FILES,
    resolveScaleDegree
};
