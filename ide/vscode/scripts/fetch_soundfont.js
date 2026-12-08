const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

// Pinned upstream commit on https://github.com/mrbumpy409/GeneralUser-GS
const UPSTREAM_COMMIT = '684543d5e5efaef08d02be50dcda8d552478fa60';
const DEFAULT_SOUNDFONT_URL = `https://raw.githubusercontent.com/mrbumpy409/GeneralUser-GS/${UPSTREAM_COMMIT}/GeneralUser-GS.sf2`;
const DEFAULT_LICENSE_URL = `https://raw.githubusercontent.com/mrbumpy409/GeneralUser-GS/${UPSTREAM_COMMIT}/documentation/LICENSE.txt`;
const EXPECTED_SHA256 = '9575028c7a1f589f5770fccc8cff2734566af40cd26ed836944e9a5152688cfe';

const IS_DEFAULT_SOUNDFONT = !process.env.MOTIF_SOUNDFONT_URL;
const SOUNDFONT_URL = process.env.MOTIF_SOUNDFONT_URL || DEFAULT_SOUNDFONT_URL;
const LICENSE_URL = process.env.MOTIF_SOUNDFONT_LICENSE_URL || DEFAULT_LICENSE_URL;

const ASSETS_DIR = path.join(__dirname, '..', 'assets');
const SOUNDFONT_OUTPUT_PATH = path.join(ASSETS_DIR, 'GeneralUser-GS.sf2');
const LICENSE_OUTPUT_PATH = path.join(ASSETS_DIR, 'GeneralUser-GS-LICENSE.txt');
const MIN_EXPECTED_BYTES = 1024 * 1024; // 1 MB sanity check

function sha256Hex(buffer) {
    return crypto.createHash('sha256').update(buffer).digest('hex');
}

async function fetchSoundFont(force) {
    if (!force && fs.existsSync(SOUNDFONT_OUTPUT_PATH)) {
        const stats = fs.statSync(SOUNDFONT_OUTPUT_PATH);
        if (stats.size >= MIN_EXPECTED_BYTES) {
            if (!IS_DEFAULT_SOUNDFONT || sha256Hex(fs.readFileSync(SOUNDFONT_OUTPUT_PATH)) === EXPECTED_SHA256) {
                console.log(`SoundFont already exists at ${SOUNDFONT_OUTPUT_PATH} (${(stats.size / (1024 * 1024)).toFixed(1)} MB). Use --force to re-download.`);
                return;
            }
            console.warn('Cached SoundFont SHA-256 mismatch; re-downloading...');
        }
    }

    console.log(`Downloading GeneralUser-GS SoundFont from ${SOUNDFONT_URL}...`);
    const response = await fetch(SOUNDFONT_URL, { redirect: 'follow' });
    if (!response.ok) {
        throw new Error(`SoundFont download failed with HTTP ${response.status} ${response.statusText}`);
    }

    const buffer = Buffer.from(await response.arrayBuffer());
    if (buffer.length < MIN_EXPECTED_BYTES) {
        throw new Error(`Downloaded SoundFont is unexpectedly small (${buffer.length} bytes).`);
    }

    const header = buffer.subarray(0, 4).toString('ascii');
    if (header !== 'RIFF') {
        throw new Error(`Downloaded file does not have a valid SF2/RIFF header (got '${header}').`);
    }

    if (IS_DEFAULT_SOUNDFONT) {
        const actualHash = sha256Hex(buffer);
        if (actualHash !== EXPECTED_SHA256) {
            throw new Error(`Downloaded SoundFont SHA-256 mismatch (expected ${EXPECTED_SHA256}, got ${actualHash}).`);
        }
    }

    fs.writeFileSync(SOUNDFONT_OUTPUT_PATH, buffer);
    console.log(`Saved SoundFont to ${SOUNDFONT_OUTPUT_PATH} (${(buffer.length / (1024 * 1024)).toFixed(1)} MB).`);
}

async function fetchLicense(force) {
    if (!force && fs.existsSync(LICENSE_OUTPUT_PATH)) {
        const stats = fs.statSync(LICENSE_OUTPUT_PATH);
        if (stats.size > 0) {
            console.log(`SoundFont license already exists at ${LICENSE_OUTPUT_PATH}. Use --force to re-download.`);
            return;
        }
    }

    console.log(`Downloading GeneralUser-GS license from ${LICENSE_URL}...`);
    const response = await fetch(LICENSE_URL, { redirect: 'follow' });
    if (!response.ok) {
        throw new Error(`License download failed with HTTP ${response.status} ${response.statusText}`);
    }

    const text = await response.text();
    if (!text.trim()) {
        throw new Error('Downloaded SoundFont license file is empty.');
    }

    fs.writeFileSync(LICENSE_OUTPUT_PATH, text, 'utf8');
    console.log(`Saved SoundFont license to ${LICENSE_OUTPUT_PATH} (${text.length} bytes).`);
}

async function main() {
    const force = process.argv.includes('--force');
    fs.mkdirSync(ASSETS_DIR, { recursive: true });
    await fetchSoundFont(force);
    await fetchLicense(force);
}

main().catch((err) => {
    console.error(`Failed to fetch SoundFont assets: ${err.message}`);
    process.exit(1);
});
