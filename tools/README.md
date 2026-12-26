# Detailed landmark models

The detailed Gedung Sate is shown in 3D from zoom 16 and replaces the simple model from `site/dist/landmarks.js`. Below zoom 16, in flat mode, on weak phones, with data saver, or if anything fails to load, the simple model stays.

## Rebuild the model (Blender 5, headless, uses nothing of an open Blender session)

    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
      --python tools/gedung_sate/build.py -- --out site/dist

Takes about 70 s (add `--fast` for a quick draft, `--preview DIR` for Workbench renders). It writes `site/dist/gedung-sate.<hash>.glb` and removes the older one. Put the new name in the `model:` of the Gedung Sate entry in `site/dist/landmarks.js`, then restart `traffic.py` (it reads the file list at start).

## Rebuild three.js

    cd tools/three && npm ci && npm run build

Writes `site/dist/three.min.<hash>.js` plus `three-license.txt`, removes the older bundle and updates the file name in `site/dist/landmark3d.js`. Restart `traffic.py` afterwards.

## Add another landmark

Add its build script output (`<name>.<hash>.glb`) to `site/dist` and one line, `model:'<name>.<hash>.glb'`, to its entry in `landmarks.js`. `modelHeight` there is the vertical scale (1.45 matches the buildings drawn by the map).
