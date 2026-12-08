import DefaultTheme from 'vitepress/theme';
import Playground from './components/Playground.vue';
import TryInPlayground from './components/TryInPlayground.vue';
import './custom.css';

export default {
    extends: DefaultTheme,
    enhanceApp({ app }) {
        app.component('Playground', Playground);
        app.component('TryInPlayground', TryInPlayground);
    },
};
