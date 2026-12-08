import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const siteDir = path.resolve(__dirname, '..');
const repoRoot = path.resolve(siteDir, '..');
const publicDir = path.join(siteDir, 'docs', 'public');
const wheelsDir = path.join(publicDir, 'wheels');
const soundfontsDir = path.join(publicDir, 'soundfonts');

const GENERALUSER_COMMIT = '684543d5e5efaef08d02be50dcda8d552478fa60';
const GENERALUSER_URL = process.env.MOTIF_SOUNDFONT_URL
    || `https://raw.githubusercontent.com/mrbumpy409/GeneralUser-GS/${GENERALUSER_COMMIT}/GeneralUser-GS.sf2`;
const GENERALUSER_LICENSE_URL = process.env.MOTIF_SOUNDFONT_LICENSE_URL
    || `https://raw.githubusercontent.com/mrbumpy409/GeneralUser-GS/${GENERALUSER_COMMIT}/documentation/LICENSE.txt`;
const GENERALUSER_SHA256 = '9575028c7a1f589f5770fccc8cff2734566af40cd26ed836944e9a5152688cfe';

// Pinned commit on https://github.com/craffel/pretty-midi containing pretty_midi/TimGM6mb.sf2
const TIMGM6MB_COMMIT = process.env.MOTIF_TIMGM6MB_COMMIT || 'c58acefd146c2c6f33c4436d2d66859032bf3956';
const TIMGM6MB_URL = process.env.MOTIF_TIMGM6MB_URL
    || `https://raw.githubusercontent.com/craffel/pretty-midi/${TIMGM6MB_COMMIT}/pretty_midi/TimGM6mb.sf2`;
const TIMGM6MB_SHA256 = process.env.MOTIF_TIMGM6MB_SHA256 || '82475b91a76de15cb28a104707d3247ba932e228bada3f47bba63c6b31aaf7a1';

const MIN_SOUNDFONT_BYTES = 1024 * 1024;

function sha256Hex(buffer) {
    return crypto.createHash('sha256').update(buffer).digest('hex');
}

function verifySf2File(filePath, expectedSha256) {
    if (!fs.existsSync(filePath)) return false;
    const stats = fs.statSync(filePath);
    if (stats.size < MIN_SOUNDFONT_BYTES) return false;
    const buffer = fs.readFileSync(filePath);
    if (buffer.subarray(0, 4).toString('ascii') !== 'RIFF') return false;
    if (expectedSha256 && sha256Hex(buffer) !== expectedSha256) return false;
    return true;
}

function findPython() {
    const candidates = [
        process.env.MOTIF_PYTHON,
        path.join(repoRoot, 'compiler', '.venv', 'Scripts', 'python.exe'),
        path.join(repoRoot, 'compiler', '.venv', 'bin', 'python'),
        'python3',
        'python',
    ].filter(Boolean);

    for (const candidate of candidates) {
        if (candidate.includes(path.sep) && !fs.existsSync(candidate)) {
            continue;
        }
        const res = spawnSync(candidate, ['-m', 'pip', '--version'], { encoding: 'utf8' });
        if (res.status === 0) {
            return candidate;
        }
    }
    throw new Error('Could not locate a Python interpreter with pip installed. Set MOTIF_PYTHON or activate compiler/.venv.');
}

function stageStaticAssets() {
    fs.mkdirSync(publicDir, { recursive: true });

    const iconSrc = path.join(repoRoot, 'assets', 'motif_icon.png');
    const iconDst = path.join(publicDir, 'motif_icon.png');
    fs.copyFileSync(iconSrc, iconDst);
    console.log(`Copied icon -> ${path.relative(repoRoot, iconDst)}`);

    const gifSrc = path.join(repoRoot, 'assets', 'hello_motif.gif');
    const gifDst = path.join(publicDir, 'hello_motif.gif');
    fs.copyFileSync(gifSrc, gifDst);
    console.log(`Copied VS Code demo GIF -> ${path.relative(repoRoot, gifDst)}`);

    const workletSrc = path.join(siteDir, 'node_modules', 'spessasynth_lib', 'dist', 'spessasynth_processor.min.js');
    const workletDst = path.join(publicDir, 'spessasynth_processor.min.js');
    if (!fs.existsSync(workletSrc)) {
        throw new Error(`spessasynth_processor.min.js not found at ${workletSrc}. Run 'npm --prefix site install' first.`);
    }
    fs.copyFileSync(workletSrc, workletDst);
    console.log(`Copied AudioWorklet processor -> ${path.relative(repoRoot, workletDst)}`);
}

function stagePythonWheels() {
    const pythonExe = findPython();
    console.log(`Building Python wheels using ${pythonExe}...`);

    fs.rmSync(wheelsDir, { recursive: true, force: true });
    fs.mkdirSync(wheelsDir, { recursive: true });

    const compilerDir = path.join(repoRoot, 'compiler');
    const hasSetuptools = spawnSync(pythonExe, ['-c', 'import setuptools'], { stdio: 'ignore' }).status === 0;
    const wheelArgs = hasSetuptools
        ? ['-m', 'pip', 'wheel', compilerDir, '--no-build-isolation', '-w', wheelsDir]
        : ['-m', 'pip', 'wheel', compilerDir, '-w', wheelsDir];
    const res = spawnSync(pythonExe, wheelArgs, { stdio: 'inherit' });
    if (res.status !== 0) {
        throw new Error(`pip wheel exited with status ${res.status}`);
    }

    const wheelFiles = fs.readdirSync(wheelsDir)
        .filter((f) => f.endsWith('.whl'))
        .sort((a, b) => {
            const aIsMotif = a.startsWith('motif_compiler-');
            const bIsMotif = b.startsWith('motif_compiler-');
            if (aIsMotif !== bIsMotif) return aIsMotif ? 1 : -1;
            return a.localeCompare(b);
        });

    if (!wheelFiles.some((f) => f.startsWith('motif_compiler-'))) {
        throw new Error('motif_compiler wheel was not produced.');
    }

    for (const wheel of wheelFiles) {
        if (!wheel.endsWith('-none-any.whl')) {
            throw new Error(`Expected pure-Python wheel (*-none-any.whl) for Pyodide compatibility, got: ${wheel}`);
        }
    }

    const manifestPath = path.join(wheelsDir, 'manifest.json');
    fs.writeFileSync(manifestPath, JSON.stringify({ wheels: wheelFiles }, null, 2) + '\n', 'utf8');
    console.log(`Staged ${wheelFiles.length} pure-Python wheels in ${path.relative(repoRoot, wheelsDir)}:`, wheelFiles.join(', '));
}

async function downloadFile(url) {
    console.log(`Downloading ${url}...`);
    const response = await fetch(url, { redirect: 'follow' });
    if (!response.ok) {
        throw new Error(`Download failed (${url}): HTTP ${response.status} ${response.statusText}`);
    }
    return Buffer.from(await response.arrayBuffer());
}

async function stageGeneralUserSoundFont() {
    const dstPath = path.join(soundfontsDir, 'GeneralUser-GS.sf2');
    const dstLicensePath = path.join(soundfontsDir, 'GeneralUser-GS-LICENSE.txt');
    const vscodeSf2Path = path.join(repoRoot, 'ide', 'vscode', 'assets', 'GeneralUser-GS.sf2');
    const vscodeLicensePath = path.join(repoRoot, 'ide', 'vscode', 'assets', 'GeneralUser-GS-LICENSE.txt');
    const expectedHash = process.env.MOTIF_SOUNDFONT_URL ? '' : GENERALUSER_SHA256;

    if (verifySf2File(dstPath, expectedHash)) {
        console.log(`GeneralUser-GS.sf2 already staged and verified (${(fs.statSync(dstPath).size / (1024 * 1024)).toFixed(1)} MB).`);
    } else if (verifySf2File(vscodeSf2Path, expectedHash)) {
        fs.copyFileSync(vscodeSf2Path, dstPath);
        console.log(`Copied verified GeneralUser-GS.sf2 from ide/vscode/assets (${(fs.statSync(dstPath).size / (1024 * 1024)).toFixed(1)} MB).`);
    } else {
        const buf = await downloadFile(GENERALUSER_URL);
        if (buf.length < MIN_SOUNDFONT_BYTES || buf.subarray(0, 4).toString('ascii') !== 'RIFF') {
            throw new Error('Downloaded GeneralUser-GS.sf2 failed SF2/RIFF validation.');
        }
        const hash = sha256Hex(buf);
        if (expectedHash && hash !== expectedHash) {
            throw new Error(`GeneralUser-GS.sf2 SHA-256 mismatch (expected ${expectedHash}, got ${hash}).`);
        }
        fs.writeFileSync(dstPath, buf);
        console.log(`Downloaded and verified GeneralUser-GS.sf2 (${(buf.length / (1024 * 1024)).toFixed(1)} MB).`);
    }

    if (!fs.existsSync(dstLicensePath) || fs.statSync(dstLicensePath).size === 0) {
        if (fs.existsSync(vscodeLicensePath) && fs.statSync(vscodeLicensePath).size > 0) {
            fs.copyFileSync(vscodeLicensePath, dstLicensePath);
        } else {
            const licBuf = await downloadFile(GENERALUSER_LICENSE_URL);
            fs.writeFileSync(dstLicensePath, licBuf);
        }
    }
}

async function stageTimGm6mbSoundFont() {
    const dstPath = path.join(soundfontsDir, 'TimGM6mb.sf2');
    const dstLicensePath = path.join(soundfontsDir, 'TimGM6mb-LICENSE.txt');
    const expectedHash = process.env.MOTIF_TIMGM6MB_URL ? '' : TIMGM6MB_SHA256;

    if (verifySf2File(dstPath, expectedHash)) {
        console.log(`TimGM6mb.sf2 already staged and verified (${(fs.statSync(dstPath).size / (1024 * 1024)).toFixed(1)} MB).`);
    } else {
        const buf = await downloadFile(TIMGM6MB_URL);
        if (buf.length < MIN_SOUNDFONT_BYTES || buf.subarray(0, 4).toString('ascii') !== 'RIFF') {
            throw new Error('Downloaded TimGM6mb.sf2 failed SF2/RIFF validation.');
        }
        const hash = sha256Hex(buf);
        if (expectedHash && hash !== expectedHash) {
            throw new Error(`TimGM6mb.sf2 SHA-256 mismatch (expected ${expectedHash}, got ${hash}).`);
        }
        fs.writeFileSync(dstPath, buf);
        console.log(`Downloaded TimGM6mb.sf2 (${(buf.length / (1024 * 1024)).toFixed(1)} MB, sha256=${hash}).`);
    }

    if (!fs.existsSync(dstLicensePath)) {
        const notice = [
            'TimGM6mb SoundFont',
            'Author: Tim Brechbill',
            'Source: https://github.com/craffel/pretty-midi/blob/main/pretty_midi/TimGM6mb.sf2',
            'License: GNU General Public License v2.0 or later (GPL-2.0-or-later)',
        ].join('\n') + '\n';
        fs.writeFileSync(dstLicensePath, notice, 'utf8');
    }
}

async function stageSoundFonts() {
    fs.mkdirSync(soundfontsDir, { recursive: true });
    await stageGeneralUserSoundFont();
    await stageTimGm6mbSoundFont();

    const manifest = {
        soundfonts: [
            {
                id: 'generaluser',
                file: 'GeneralUser-GS.sf2',
                bytes: fs.statSync(path.join(soundfontsDir, 'GeneralUser-GS.sf2')).size,
            },
            {
                id: 'timgm6mb',
                file: 'TimGM6mb.sf2',
                bytes: fs.statSync(path.join(soundfontsDir, 'TimGM6mb.sf2')).size,
            },
        ],
    };
    fs.writeFileSync(path.join(soundfontsDir, 'manifest.json'), JSON.stringify(manifest, null, 2) + '\n', 'utf8');
}

async function main() {
    const skipWheels = process.argv.includes('--skip-wheels');
    const skipSoundfonts = process.argv.includes('--skip-soundfonts');
    stageStaticAssets();
    if (!skipWheels) {
        stagePythonWheels();
    } else {
        console.log('Skipping Python wheel build (--skip-wheels).');
    }
    if (!skipSoundfonts) {
        await stageSoundFonts();
    } else {
        console.log('Skipping SoundFont downloads (--skip-soundfonts).');
    }
    console.log('Site asset preparation complete.');
}

main().catch((err) => {
    console.error(`Asset preparation failed: ${err.message}`);
    process.exit(1);
});
