import {defineConfig} from 'vitest/config';

// The camera and layout tests are arithmetic, not waiting: beside a render they can take several times their usual second or
// two, and the default 5 s limit then stops a film that has nothing wrong with it.
export default defineConfig({test: {testTimeout: 60_000}});
