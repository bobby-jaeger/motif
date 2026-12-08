"""Music theory constants and pitch, scale degree, dynamic, and part parsing helpers."""

import re
from typing import Any, Tuple, Union

# Musical scale step offsets from the tonic root
SCALES = {
    'major': [0, 2, 4, 5, 7, 9, 11],
    'minor': [0, 2, 3, 5, 7, 8, 10],
    'natural_minor': [0, 2, 3, 5, 7, 8, 10],
    'harmonic_minor': [0, 2, 3, 5, 7, 8, 11],
    'melodic_minor': [0, 2, 3, 5, 7, 9, 11],
    'dorian': [0, 2, 3, 5, 7, 9, 10],
    'phrygian': [0, 1, 3, 5, 7, 8, 10],
    'lydian': [0, 2, 4, 6, 7, 9, 11],
    'mixolydian': [0, 2, 4, 5, 7, 9, 10],
    'locrian': [0, 1, 3, 5, 6, 8, 10],
    'pentatonic_major': [0, 2, 4, 7, 9],
    'pentatonic_minor': [0, 3, 5, 7, 10],
}

# Pitch offset values from C
PITCH_OFFSETS = {
    'C': 0, 'C#': 1, 'Db': 1, 'D': 2, 'D#': 3, 'Eb': 3, 'E': 4,
    'F': 5, 'F#': 6, 'Gb': 6, 'G': 7, 'G#': 8, 'Ab': 8, 'A': 9,
    'A#': 10, 'Bb': 10, 'B': 11,
}

# General MIDI instrument and drum kit name-to-program mapping
GM_INSTRUMENTS = {
    'acousticgrandpiano': 0, 'grandpiano': 0, 'piano': 0,
    'brightacousticpiano': 1, 'brightpiano': 1,
    'electricgrandpiano': 2,
    'honkytonkpiano': 3, 'honkytonk': 3,
    'electricpiano1': 4, 'electricpiano': 4,
    'electricpiano2': 5,
    'harpsichord': 6,
    'clavi': 7, 'clavinet': 7,
    'celesta': 8,
    'glockenspiel': 9, 'glock': 9,
    'musicbox': 10,
    'vibraphone': 11, 'vibes': 11,
    'marimba': 12,
    'xylophone': 13,
    'tubularbells': 14,
    'dulcimer': 15,
    'drawbarorgan': 16,
    'percussiveorgan': 17,
    'rockorgan': 18,
    'churchorgan': 19,
    'reedorgan': 20,
    'accordion': 21,
    'harmonica': 22,
    'tangoaccordion': 23,
    'acousticguitarnylon': 24, 'nylonguitar': 24, 'nylonacoustic': 24,
    'acousticguitarsteel': 25, 'steelguitar': 25, 'steelacoustic': 25,
    'electricguitarjazz': 26, 'jazzguitar': 26,
    'electricguitarclean': 27, 'cleanguitar': 27,
    'electricguitarmuted': 28, 'mutedguitar': 28,
    'overdrivenguitar': 29,
    'distortionguitar': 30,
    'guitarharmonics': 31,
    'acousticbass': 32,
    'electricbassfinger': 33, 'fingerbass': 33,
    'electricbasspick': 34, 'pickbass': 34,
    'fretlessbass': 35,
    'slapbass1': 36,
    'slapbass2': 37,
    'synthbass1': 38, 'synthbass': 38,
    'synthbass2': 39,
    'violin': 40,
    'viola': 41,
    'cello': 42,
    'contrabass': 43, 'doublebass': 43,
    'tremolostrings': 44,
    'pizzicatostrings': 45, 'pizzicato': 45,
    'orchestralharp': 46, 'harp': 46,
    'timpani': 47,
    'stringensemble1': 48, 'strings': 48,
    'stringensemble2': 49,
    'synthstrings1': 50,
    'synthstrings2': 51,
    'choiraahs': 52, 'choir': 52,
    'voiceoohs': 53,
    'synthvoice': 54, 'synthvox': 54,
    'orchestrahit': 55, 'orchhit': 55,
    'trumpet': 56,
    'trombone': 57,
    'tuba': 58,
    'mutedtrumpet': 59,
    'frenchhorn': 60, 'horn': 60,
    'brasssection': 61, 'brass': 61,
    'synthbrass1': 62,
    'synthbrass2': 63,
    'sopranosax': 64,
    'altosax': 65,
    'tenorsax': 66,
    'baritonesax': 67,
    'oboe': 68,
    'englishhorn': 69,
    'bassoon': 70,
    'clarinet': 71,
    'piccolo': 72,
    'flute': 73,
    'recorder': 74,
    'panflute': 75,
    'blownbottle': 76,
    'shakuhachi': 77,
    'whistle': 78,
    'ocarina': 79,
    'lead1square': 80, 'squarelead': 80, 'square': 80,
    'lead2sawtooth': 81, 'sawtoothlead': 81, 'sawtooth': 81, 'saw': 81,
    'lead3calliope': 82,
    'lead4chiff': 83,
    'lead5charang': 84,
    'lead6voice': 85,
    'lead7fifths': 86,
    'lead8basslead': 87,
    'pad1newage': 88,
    'pad2warm': 89, 'warmpad': 89,
    'pad3polysynth': 90,
    'pad4choir': 91,
    'pad5bowed': 92,
    'pad6metallic': 93,
    'pad7halo': 94,
    'pad8sweep': 95,
    'fx1rain': 96,
    'fx2soundtrack': 97,
    'fx3crystal': 98,
    'fx4atmosphere': 99,
    'fx5brightness': 100,
    'fx6goblins': 101,
    'fx7echoes': 102,
    'fx8scifi': 103,
    'sitar': 104,
    'banjo': 105,
    'shamisen': 106,
    'koto': 107,
    'kalimba': 108,
    'bagpipe': 109,
    'fiddle': 110,
    'shanai': 111,
    'tinklebell': 112,
    'agogo': 113,
    'steeldrums': 114, 'steeldrum': 114,
    'woodblock': 115,
    'taikodrum': 116, 'taiko': 116,
    'melodictom': 117,
    'synthdrum': 118,
    'reversecymbal': 119,
    'guitarfretnoise': 120,
    'breathnoise': 121,
    'seashore': 122,
    'birdtweet': 123,
    'telephonering': 124,
    'helicopter': 125,
    'applause': 126,
    'gunshot': 127,
    # General MIDI Drum Kits (normally used on channel 9)
    'standardkit': 0, 'standard': 0,
    'roomkit': 8, 'room': 8,
    'powerkit': 16, 'power': 16,
    'electronickit': 24, 'electronic': 24, 'synthkit': 24,
    'jazzkit': 32, 'jazz': 32,
    'brushkit': 40, 'brush': 40,
    'orchestrakit': 48, 'orchestradrums': 48,
    'sfxkit': 56,
}


def normalize_instrument_name(name: str) -> str:
    """Normalize an instrument or drum kit name for case/punctuation-insensitive GM lookup."""
    return "".join(c for c in name.lower() if c.isalnum())

DYNAMIC_MARKINGS = {
    'ppp': 16,
    'pp': 33,
    'p': 49,
    'mp': 64,
    'mf': 80,
    'f': 96,
    'ff': 112,
    'fff': 127,
}

PITCH_PATTERN = re.compile(r"^[A-G][#b]?[0-9]?$")
SCALE_DEGREE_PATTERN = re.compile(r"^([0-9]+)([#b])?(?:@(-?[0-9]+))?$")


def parse_dynamic_marking(val: Any) -> int:
    """Convert volume values or dynamic markings (e.g. 'ppp', 'ff') to integer (0-127)."""
    if isinstance(val, str):
        normalized = val.strip().lower()
        if normalized in DYNAMIC_MARKINGS:
            return DYNAMIC_MARKINGS[normalized]
        try:
            return int(normalized)
        except ValueError:
            raise ValueError(f"Unknown dynamic marking or volume value: '{val}'") from None
    return int(val)


def parse_part(val: Any) -> Union[str, int]:
    """Convert part string/number to normalized part value (keeps string if named part)."""
    if isinstance(val, str):
        try:
            return int(val)
        except ValueError:
            return val
    if isinstance(val, int):
        return val
    try:
        return int(val)
    except (ValueError, TypeError):
        return val


def parse_pitch_string(pitch_str: str, default_octave: int) -> Tuple[str, str, int]:
    """Parse pitch strings like C4, F#3, Bb into (letter, accidental, octave)."""
    letter = pitch_str[0].upper()
    accidental = ""
    octave = default_octave

    idx = 1
    if idx < len(pitch_str) and pitch_str[idx] in ('#', 'b'):
        accidental = pitch_str[idx]
        idx += 1

    if idx < len(pitch_str):
        try:
            octave = int(pitch_str[idx:])
        except ValueError:
            pass

    return letter, accidental, octave


def parse_scale_degree_string(sd_str: str, default_octave: int) -> Tuple[int, str, int]:
    """Parse scale degree strings like 4, 4#, 1@3, 8#, 10b@-1 into (degree, accidental, octave)."""
    match = SCALE_DEGREE_PATTERN.match(sd_str)
    if not match:
        raise ValueError(f"Invalid scale degree string: '{sd_str}'")
    degree = int(match.group(1))
    accidental = match.group(2) or ""
    octave = int(match.group(3)) if match.group(3) is not None else default_octave
    return degree, accidental, octave


def pitch_to_semitones(letter: str, accidental: str, octave: int) -> int:
    """Map pitch components to standard semitones relative to C-1 (0)."""
    base = PITCH_OFFSETS.get(letter, 0)
    if accidental == '#':
        base += 1
    elif accidental == 'b':
        base -= 1
    semitones = (octave + 1) * 12 + base
    return max(0, min(127, semitones))


def scale_degree_to_semitones(degree: int, key: str, scale: str, octave: int) -> int:
    """Map a scale degree (1-7+) to standard semitones relative to C-1 (0)."""
    key_offset = PITCH_OFFSETS.get(key, 0)
    scale_intervals = SCALES.get(scale, SCALES['major'])
    scale_len = len(scale_intervals)

    # Convert 1-indexed degree to 0-indexed step
    step = degree - 1
    octave_shift = step // scale_len
    scale_index = step % scale_len

    root_semitones = (octave + 1) * 12 + key_offset
    semitones = root_semitones + octave_shift * 12 + scale_intervals[scale_index]
    return max(0, min(127, semitones))
