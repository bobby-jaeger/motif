const esbuild = require('esbuild');
const fs = require('fs');
const path = require('path');

const projectRoot = __dirname;
const assetsDir = path.join(projectRoot, 'assets');
const srcWebview = path.join(projectRoot, 'src', 'webview');

if (!fs.existsSync(assetsDir)) {
    fs.mkdirSync(assetsDir, { recursive: true });
}

// 1. Bundle src/webview/player.js to assets/player_bundle.js
console.log('Bundling webview player script...');
try {
    esbuild.buildSync({
        entryPoints: [path.join(srcWebview, 'player.js')],
        bundle: true,
        minify: true,
        sourcemap: false,
        outfile: path.join(assetsDir, 'player_bundle.js'),
        format: 'iife', // Browser-compatible IIFE format
        target: ['es2020'],
        logLevel: 'info',
    });
    console.log('Webview player script bundled successfully!');
} catch (e) {
    console.error('Failed to bundle webview player script:', e);
    process.exit(1);
}

// 2. Copy spessasynth_processor.min.js to assets
const processorSrc = path.join(projectRoot, 'node_modules', 'spessasynth_lib', 'dist', 'spessasynth_processor.min.js');
const processorDst = path.join(assetsDir, 'spessasynth_processor.min.js');

console.log('Copying spessasynth AudioWorklet processor...');
if (fs.existsSync(processorSrc)) {
    fs.copyFileSync(processorSrc, processorDst);
    console.log('Worklet processor copied successfully!');
} else {
    console.error(`Error: AudioWorklet processor not found at: ${processorSrc}`);
    process.exit(1);
}

console.log('Build completed successfully!');
