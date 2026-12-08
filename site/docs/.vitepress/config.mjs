import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vitepress';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const repoRoot = path.resolve(__dirname, '../../..');

const motifGrammar = JSON.parse(
    fs.readFileSync(path.join(repoRoot, 'ide', 'vscode', 'syntaxes', 'motif.tmLanguage.json'), 'utf8'),
);

const base = process.env.VITEPRESS_BASE || '/motif/';
const DEFAULT_CF_ANALYTICS_TOKEN = 'e8529bc929ea4e9f8214ccf05eb147b6';
const isProdBuild = process.argv.includes('build');
const cfAnalyticsToken = (
    process.env.CF_WEB_ANALYTICS_TOKEN || (isProdBuild ? DEFAULT_CF_ANALYTICS_TOKEN : '')
).trim();

const head = [
    ['link', { rel: 'icon', type: 'image/png', href: `${base}motif_icon.png` }],
];

if (cfAnalyticsToken) {
    head.push([
        'script',
        {
            defer: '',
            src: 'https://static.cloudflareinsights.com/beacon.min.js',
            'data-cf-beacon': JSON.stringify({ token: cfAnalyticsToken }),
        },
    ]);
}

export default defineConfig({
    title: 'Motif',
    description: 'A declarative, structural language for composing and compiling music.',
    base,
    cleanUrls: true,
    lastUpdated: true,

    head,

    markdown: {
        languages: [
            {
                ...motifGrammar,
                name: 'motif',
                aliases: ['mtf'],
            },
        ],
    },

    vite: {
        server: {
            fs: {
                allow: [repoRoot],
            },
        },
        worker: {
            format: 'es',
        },
        optimizeDeps: {
            exclude: ['spessasynth_lib'],
        },
    },

    themeConfig: {
        logo: '/motif_icon.png',
        siteTitle: 'Motif',

        search: {
            provider: 'local',
        },

        outline: {
            level: [2, 3],
        },

        nav: [
            { text: 'Guide', link: '/guide/introduction', activeMatch: '/guide/' },
            { text: 'Language', link: '/language/file-structure', activeMatch: '/language/' },
            { text: 'Reference', link: '/reference/builtins', activeMatch: '/reference/' },
            { text: 'Examples', link: '/examples/', activeMatch: '/examples/' },
            { text: 'Playground', link: '/playground' },
        ],

        sidebar: {
            '/guide/': [
                {
                    text: 'Getting Started',
                    items: [
                        { text: 'Introduction', link: '/guide/introduction' },
                        { text: 'Installation', link: '/guide/installation' },
                        { text: 'Quick Start Tutorial', link: '/guide/quick-start' },
                        { text: 'VS Code Extension', link: '/guide/vscode' },
                    ],
                },
            ],
            '/language/': [
                {
                    text: 'Language Guide',
                    items: [
                        { text: 'File Structure & Metadata', link: '/language/file-structure' },
                        { text: 'Pitches & Scale Degrees', link: '/language/pitches-and-scales' },
                        { text: 'Durations & Rests', link: '/language/durations-and-rests' },
                        { text: 'Sequences, Superpositions & Chords', link: '/language/structures' },
                        { text: 'Variables & Repetition', link: '/language/variables-and-repetition' },
                        { text: 'Templates & Parameters', link: '/language/templates' },
                        { text: 'Pipelines & each()', link: '/language/pipelines-and-each' },
                        { text: 'Imports & Standard Libraries', link: '/language/imports' },
                    ],
                },
            ],
            '/reference/': [
                {
                    text: 'Reference',
                    items: [
                        { text: 'Built-In Functions', link: '/reference/builtins' },
                        { text: 'Standard Library', link: '/reference/standard-library' },
                        { text: 'Scales, Dynamics & Instruments', link: '/reference/scales-and-instruments' },
                        { text: 'CLI Reference', link: '/reference/cli' },
                        { text: 'Troubleshooting & Pitfalls', link: '/reference/troubleshooting' },
                    ],
                },
            ],
            '/examples/': [
                {
                    text: 'Examples',
                    items: [
                        { text: 'Bundled Compositions', link: '/examples/' },
                    ],
                },
            ],
        },

        socialLinks: [
            { icon: 'github', link: 'https://github.com/bobby-jaeger/motif' },
        ],

        footer: {
            message: 'Released under the MIT License.',
            copyright: 'Copyright © 2026-present - Bobby Jaeger',
        },
    },
});
