import happyBirthday from '../../../examples/01_happy_birthday.mtf?raw';
import odeToJoy from '../../../examples/02_ode_to_joy.mtf?raw';
import korobeiniki from '../../../examples/03_korobeiniki.mtf?raw';
import canonInD from '../../../examples/04_canon_in_d.mtf?raw';

const STARTER_CODE = `metadata: {
  title: "Quick Starter",
  key: "C",
  scale: "major",
  tempo: 100
}

import std.chords

melody = [ E5/4, G, F, D, E/2, C/2 ]
  | part("melody") | instrument("acousticgrandpiano")

backing = [ chords.I/2, chords.V/2, chords.vi/2, chords.I/2 ]
  | each(arpeggiate)
  | shift_octave(-1)
  | part("backing") | instrument("harp") | volume("mp")

main = { melody, backing }
`;

export const PLAYGROUND_EXAMPLES = [
    {
        id: 'starter',
        label: 'Quick Starter: Melody & Arpeggios',
        code: STARTER_CODE,
    },
    {
        id: '01_happy_birthday',
        label: '01: Happy Birthday to You',
        code: happyBirthday,
    },
    {
        id: '02_ode_to_joy',
        label: '02: Ode to Joy',
        code: odeToJoy,
    },
    {
        id: '03_korobeiniki',
        label: '03: Korobeiniki (Modern Synth)',
        code: korobeiniki,
    },
    {
        id: '04_canon_in_d',
        label: '04: Canon in D',
        code: canonInD,
    },
];

export function getExampleById(id) {
    return PLAYGROUND_EXAMPLES.find((ex) => ex.id === id) || PLAYGROUND_EXAMPLES[0];
}
