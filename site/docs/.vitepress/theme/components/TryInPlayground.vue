<script setup>
import { computed, onMounted, ref } from 'vue';
import { withBase } from 'vitepress';
import { encodeCodeToHashSync } from '../../../../src/playground/share.js';

const props = defineProps({
    code: { type: String, default: '' },
    preset: { type: String, default: '' },
    target: { type: String, default: '' },
    label: { type: String, default: 'Try in Playground →' },
});

const rootEl = ref(null);
const extractedCode = ref('');

onMounted(() => {
    if (!props.code && !props.preset && rootEl.value) {
        const codeNode = rootEl.value.querySelector('pre code');
        if (codeNode) {
            extractedCode.value = codeNode.textContent || '';
        }
    }
});

const href = computed(() => {
    const basePlayground = withBase('/playground');
    if (props.preset) {
        const params = new URLSearchParams();
        params.set('example', props.preset);
        if (props.target) params.set('target', props.target);
        return `${basePlayground}#${params.toString()}`;
    }
    const source = props.code || extractedCode.value;
    if (source) {
        return `${basePlayground}${encodeCodeToHashSync(source, props.target)}`;
    }
    return basePlayground;
});
</script>

<template>
    <div ref="rootEl" class="motif-try-wrapper">
        <slot />
        <div class="motif-try-bar">
            <a class="motif-try-btn" :href="href">
                {{ label }}
            </a>
        </div>
    </div>
</template>
