# Detailed landmark models

In 3D from zoom 16, the map loads up to two nearby detailed landmarks. Below zoom 16, in flat mode, on weak phones, with data saver, or if anything fails to load, the simple models from `site/dist/landmarks.js` stay.

## Rebuild the model (Blender 5, headless, uses nothing of an open Blender session)

    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
      --python tools/landmarks/gedung_sate.py -- --out site/dist

Choose the landmark script in `tools/landmarks/` matching the model name, with underscores in place of hyphens. Each uses `lib.py` for geometry helpers, baking and export. Add `--fast` for a quick draft or `--preview DIR` for Workbench renders. Each script replaces its own `<name>.<hash>.glb`. Update the corresponding `model` in `site/dist/landmarks.js`, then restart `traffic.py` (it reads the file list at start).

## Rebuild three.js

    cd tools/three && npm ci && npm run build

Writes `site/dist/three.min.<hash>.js` plus `three-license.txt`, removes the older bundle and updates the file name in `site/dist/landmark3d.js`. Restart `traffic.py` afterwards.

## Add another landmark

Add its build script output (`<name>.<hash>.glb`) to `site/dist` and one line, `model:'<name>.<hash>.glb'`, to its entry in `landmarks.js`. `modelHeight` there is the vertical scale (1.45 matches the buildings drawn by the map).
