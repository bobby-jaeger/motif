export class PlaygroundCompilerClient {
    constructor(baseUrl, onStatus) {
        this.baseUrl = baseUrl;
        this.onStatus = onStatus || (() => {});
        this.worker = null;
        this.nextId = 1;
        this.pending = new Map();
        this.initPromise = null;
    }

    ensureWorker() {
        if (this.worker) return;
        this.worker = new Worker(new URL('./pyodideWorker.js', import.meta.url), { type: 'module' });
        this.worker.addEventListener('message', (event) => {
            const msg = event.data || {};
            if (msg.type === 'status') {
                this.onStatus(msg.status, msg.detail || '');
                return;
            }
            const entry = this.pending.get(msg.id);
            if (!entry) return;
            this.pending.delete(msg.id);
            if (msg.ok) {
                entry.resolve(msg.result);
            } else {
                entry.reject(new Error(msg.error || 'Worker request failed'));
            }
        });
        this.worker.addEventListener('error', (err) => {
            this.onStatus('error', err.message || 'Compiler worker failed');
        });
    }

    request(action, payload) {
        this.ensureWorker();
        const id = this.nextId++;
        return new Promise((resolve, reject) => {
            this.pending.set(id, { resolve, reject });
            this.worker.postMessage({ id, action, payload });
        });
    }

    init() {
        if (!this.initPromise) {
            this.initPromise = this.request('init', { baseUrl: this.baseUrl }).catch((err) => {
                this.initPromise = null;
                throw err;
            });
        }
        return this.initPromise;
    }

    async check(code) {
        await this.init();
        return this.request('check', { code, baseUrl: this.baseUrl });
    }

    async compile(code, target = '') {
        await this.init();
        return this.request('compile', { code, target, baseUrl: this.baseUrl });
    }

    destroy() {
        if (this.worker) {
            this.worker.terminate();
            this.worker = null;
        }
        for (const entry of this.pending.values()) {
            entry.reject(new Error('Compiler client terminated'));
        }
        this.pending.clear();
        this.initPromise = null;
    }
}
