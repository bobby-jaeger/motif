export function getSoundFontPresets(baseUrl) {
    const base = baseUrl.endsWith('/') ? baseUrl : `${baseUrl}/`;
    return [
        {
            id: 'generaluser',
            label: 'GeneralUser GS',
            sizeLabel: '~31 MB',
            description: 'High-quality General MIDI & GS SoundFont (matches the VS Code extension)',
            fileName: 'GeneralUser-GS.sf2',
            url: `${base}soundfonts/GeneralUser-GS.sf2`,
            approxBytes: 32297000,
        },
        {
            id: 'timgm6mb',
            label: 'TimGM6mb',
            sizeLabel: '~5.7 MB',
            description: 'Compact General MIDI SoundFont for faster loading or mobile connections',
            fileName: 'TimGM6mb.sf2',
            url: `${base}soundfonts/TimGM6mb.sf2`,
            approxBytes: 5995000,
        },
    ];
}
