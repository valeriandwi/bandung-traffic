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
            assert.equal(new Set(places.map(p=>p.key)).size, 9);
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
                    assert(Math.hypot(x,y) < ({'trans-studio':215, gbla:155}[place.key] || 120) && z >= 0);
                    assert([r,g,b].every(n=>n>=0 && n<=1));
                    height = Math.max(height,z);
                }
                assert(height > 10 && height < 110, place.name);
            }
            assert(triangles < 20000);
        """], cwd=DIST, check=True)

    def test_pasupati_is_grounded_and_keeps_both_carriageways_open(self):
        subprocess.run(["node", "-e", """
            const assert = require('node:assert/strict');
            const {places, mesh} = require('./landmarks.js');
            const bridge = places.find(p=>p.key==='pasupati');
            const data = mesh({...bridge, angle:0}); // along, across, up in metres
            const edges = new Map(), grounded = new Set();
            assert(Math.abs(Math.max(...data.filter((_,i)=>i%6===2))-35.29)<.01);
            for (let i=0; i<data.length; i+=18) {
                const points = [0,6,12].map(j=>data.slice(i+j,i+j+3));
                // Check whole triangles, including beams spanning both lanes.
                assert(points.every(([,y])=>Math.abs(y)<=1.5) ||
                       [-1,1].some(side=>points.every(([,y,z])=>side*y>=15 && z<=1.21)));
                const keys = points.map(p=>p.join(','));
                for (const [k,p] of points.entries()) {
                    if (p[2]===0) grounded.add(keys[k]);
                    if (!edges.has(keys[k])) edges.set(keys[k],new Set());
                    for (const key of keys) edges.get(keys[k]).add(key);
                }
            }
            // Follow shared vertices from ground through the pylon and stays.
            for (const key of grounded) for (const next of edges.get(key)) grounded.add(next);
            assert.equal(grounded.size,edges.size);
        """], cwd=DIST, check=True)

    def test_gbla_is_grounded_open_and_covers_only_the_mapped_block(self):
        subprocess.run(["node", "-e", """
            const assert = require('node:assert/strict');
            const {places, mesh} = require('./landmarks.js');
            const data = mesh(places.find(p=>p.key==='gbla')); // east, south, up in metres
            const edges = new Map(), grounded = new Set();
            // Corners of the map's own 5 m stadium block, which cannot be hidden: the model must cover them.
            const bare = new Set([[107,-90],[-106,-86],[110,-76],[-85,-101],[54,-137],[107,78],[97,98],[-83,114],[44,143],[56,60],[-54,-54]]);
            const cross = (a,b,p)=>(b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0]);
            for (let i=0; i<data.length; i+=18) {
                const points = [0,6,12].map(j=>data.slice(i+j,i+j+3));
                for (const p of bare) {
                    const sides = points.map((a,k)=>cross(a,points[(k+1)%3],p));
                    if (points.every(q=>q[2]>5) && (sides.every(n=>n>0) || sides.every(n=>n<0))) bare.delete(p);
                }
                // The ring road runs 115 m east and 125 m west of the centre, and 158 m south.
                assert(points.every(([x,y])=>Math.abs(x)<=114.5 && Math.abs(y)<=153));
                // Open sky over the mapped 69.5 x 106.4 m pitch.
                const middle = [0,1,2].map(k=>(points[0][k]+points[1][k]+points[2][k])/3);
                assert(middle[2]<1 || Math.abs(middle[0])>34.7 || Math.abs(middle[1])>53.2);
                const keys = points.map(p=>p.join(','));
                for (const [k,p] of points.entries()) {
                    if (p[2]===0) grounded.add(keys[k]);
                    if (!edges.has(keys[k])) edges.set(keys[k],new Set());
                    for (const key of keys) edges.get(keys[k]).add(key);
                }
            }
            assert.deepEqual([...bare],[]);
            for (const key of grounded) for (const next of edges.get(key)) grounded.add(next);
            assert.equal(grounded.size,edges.size);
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


@unittest.skipUnless(shutil.which("node"), "Node is not installed")
class NearestCameraTests(unittest.TestCase):
    def run_node(self, body):
        subprocess.run(["node", "-e", "const assert=require('node:assert/strict');"
                        "const L=require('./landmarks.js');const sate=L.places[0];" + body],
                       cwd=DIST, check=True)

    def test_six_nearest_come_nearest_first_without_hidden_or_position_less_cameras(self):
        self.run_node("""
            const [lng, lat] = sate.at;
            // 0.001 degrees of latitude is about 111 m. Eight cameras, shuffled, plus the ones to leave out.
            const at = (k, extra={}) => ({lat: String(lat + k*0.001), lng: String(lng), ...extra});
            const cams = [at(5), at(-2), at(8), at(1), at(-7), at(3), at(0.5), at(-4),
                          at(0.1, {skip: true}), at(0.2, {lat: '', lng: ''}), at(0.3, {lat: null, lng: null}), {}];
            const got = L.nearest(sate, cams);
            assert.deepEqual(got.map(r => r.i), [6, 3, 1, 5, 7, 0]);
            assert(got.every((r, k) => k === 0 || got[k-1].m <= r.m));
            assert(Math.abs(got[3].m - 333.6) < 1, got[3].m);
            assert.deepEqual(L.nearest(sate, cams.slice(0, 2)).map(r => r.i), [1, 0]);
            assert.deepEqual(L.nearest(sate, []), []);
        """)

    def test_longitude_distance_shrinks_with_latitude(self):
        self.run_node("""
            const [lng, lat] = sate.at;
            const [r] = L.nearest(sate, [{lat: String(lat), lng: String(lng + 0.001)}]);
            assert(Math.abs(r.m - 110.4) < 1, r.m);
        """)

    def test_distance_uses_metres_under_a_kilometre_and_the_language_decimal(self):
        self.run_node("""
            const out = m => [L.distance(m, 'id'), L.distance(m, 'en')];
            assert.deepEqual(out(0), ['0 m', '0 m']);
            assert.deepEqual(out(344), ['340 m', '340 m']);
            assert.deepEqual(out(345), ['350 m', '350 m']);
            assert.deepEqual(out(994), ['990 m', '990 m']);
            assert.deepEqual(out(996), ['1,0 km', '1.0 km']);
            assert.deepEqual(out(1249), ['1,2 km', '1.2 km']);
            assert.deepEqual(out(12345), ['12,3 km', '12.3 km']);
        """)

    def test_row_state_never_shows_an_old_reading_as_current(self):
        self.run_node("""
            assert.equal(L.rowState(true, {held: false}), 'unavailable');
            assert.equal(L.rowState(true, null), 'unavailable');
            assert.equal(L.rowState(false, null), 'none');
            assert.equal(L.rowState(false, {held: true}), 'held');
            assert.equal(L.rowState(false, {held: false}), 'current');
        """)
