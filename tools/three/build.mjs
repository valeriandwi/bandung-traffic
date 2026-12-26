// Builds ../../site/dist/three.min.<hash>.js from entry.js and copies three's licence next to it.
import {build} from 'esbuild';
import {createHash} from 'node:crypto';
import {copyFileSync, readdirSync, readFileSync, rmSync, writeFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

const dist = fileURLToPath(new URL('../../site/dist/', import.meta.url));
const {outputFiles: [out]} = await build({
  entryPoints: [fileURLToPath(new URL('entry.js', import.meta.url))],
  bundle: true, minify: true, format: 'esm', target: 'es2020', write: false, legalComments: 'none',
});
const name = `three.min.${createHash('sha256').update(out.contents).digest('hex').slice(0, 8)}.js`;
for (const old of readdirSync(dist)) if (/^three\.min\.[0-9a-f]{8}\.js$/.test(old)) rmSync(dist + old);
writeFileSync(dist + name, out.contents);
copyFileSync(fileURLToPath(new URL('node_modules/three/LICENSE', import.meta.url)), dist + 'three-license.txt');
// The loader names the file it imports; keep that in step.
const loader = dist + 'landmark3d.js';
writeFileSync(loader, readFileSync(loader, 'utf8').replace(/three\.min\.[0-9a-f]{8}\.js/, name));
console.log(name, out.contents.length, 'bytes');
