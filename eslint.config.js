// Lint rules for the page's scripts, as strict as those for the package (ADR 0015, 0017). The simulator is one script in
// parts: simulator.html.j2 puts simulator_*.js in order into one <script>, so a name declared at the top of one part is
// known in the others. They are read here, so that a name no part declares is still an error.
import { readdirSync, readFileSync } from 'node:fs';
import js from '@eslint/js';
import globals from 'globals';

const HERE = 'src/kbp/render/templates';
const FROM_THE_BUILD = ['PLAN', 'POOL', 'MANAGERS', 'SEEN_FROM']; // simulator.html.j2 writes these
const parts = readdirSync(HERE).filter(name => /^simulator.*\.js$/.test(name));
const texts = Object.fromEntries(parts.map(name => [name, readFileSync(`${HERE}/${name}`, 'utf8')]));
const declared = name => [...texts[name].matchAll(/^(?:const|let|function) (\w+)/gm)].map(m => m[1]);
const usedElsewhere = (word, name) =>
  parts.some(other => other !== name && new RegExp(`\\b${word}\\b`).test(texts[other]));

const names = parts.flatMap(declared);
const twice = names.filter((word, i) => names.indexOf(word) !== i);
if (twice.length) throw new Error(`declared in two parts of the simulator: ${twice.join(', ')}`);

const rules = {
  'max-len': ['error', { code: 120 }],
  'max-lines-per-function': ['error', { max: 60, skipComments: true }],
  complexity: ['error', 10],
  curly: ['error', 'multi-line'],
  eqeqeq: 'error',
  'no-var': 'error',
  'one-var': ['error', 'never'],
  'prefer-const': 'error',
};
const part = name => ({
  files: [`${HERE}/${name}`],
  languageOptions: {
    globals: Object.fromEntries(
      [...FROM_THE_BUILD, ...names].filter(word => !declared(name).includes(word)).map(word => [word, 'writable']),
    ),
  },
  rules: {
    // what another part uses is used
    'no-unused-vars': [
      'error',
      {
        varsIgnorePattern: `^(${declared(name)
          .filter(word => usedElsewhere(word, name))
          .join('|')})$`,
      },
    ],
  },
});

// premier.html.j2 writes this one.
const premier = { files: [`${HERE}/premier.js`], languageOptions: { globals: { PREMIER: 'readonly' } } };

export default [
  { files: [`${HERE}/*.js`], languageOptions: { sourceType: 'script', ecmaVersion: 2024, globals: globals.browser } },
  { ...js.configs.recommended, files: [`${HERE}/*.js`], rules: { ...js.configs.recommended.rules, ...rules } },
  premier,
  ...parts.map(part),
];
