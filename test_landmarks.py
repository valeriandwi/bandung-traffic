"""Geometry and camera label checks for the Bandung landmark layer."""
import shutil
import subprocess
import unittest
from pathlib import Path

DIST = Path(__file__).resolve().parent / "site" / "dist"


@unittest.skipUnless(shutil.which("node"), "Node is not installed")
class LandmarkTests(unittest.TestCase):
    def test_models_are_finite_and_fit_the_map(self):
        subprocess.run(["node", "-e", """
            const assert = require('node:assert/strict');
            const {places, mesh} = require('./landmarks.js');
            assert.equal(new Set(places.map(p=>p.key)).size, 6);
            let triangles = 0;
            for (const place of places) {
                const [lng, lat] = place.at;
                assert(lng > 107.5 && lng < 107.8 && lat > -7 && lat < -6.8);
                const data = mesh(place);
                assert(data.length > 0 && data.length % 18 === 0, place.name);
                assert(data.every(Number.isFinite));
                triangles += data.length / 18;
                let height = 0;
                for (let i=0; i<data.length; i+=6) {
                    const [x,y,z,r,g,b] = data.subarray(i,i+6);
                    assert(Math.hypot(x,y) < 120 && z >= 0);
                    assert([r,g,b].every(n=>n>=0 && n<=1));
                    height = Math.max(height,z);
                }
                assert(height > 10 && height < 110, place.name);
            }
            assert(triangles < 20000);
        """], cwd=DIST, check=True)

    def test_camera_hover_can_show_details_over_landmark(self):
        subprocess.run(["node", "-e", """
            const assert = require('node:assert/strict');
            const {place} = require('./labels.js');
            const camera = {x:200, y:200, w:100, h:30};
            const area = {l:50, t:50, r:350, b:350};
            const count = (focus, model) =>
                place([{...camera,focus}], [{...area,model}], 400, 400).length;
            assert.equal(count(0,true),0);
            assert.equal(count(2,true),1);
            assert.equal(count(2,false),0);
        """], cwd=DIST, check=True)
