# PMK MuJoCo example

A PAL TIAGo in MuJoCo tidies a table. What it moves, where it holds it and
where it puts it are decided from PMK knowledge
(`PMK/interfaceprologcpp/owl/know.owl`, the file that `prolog/pmk.pl` loads).

Video of one run: [demo.mp4](demo.mp4).

## What it shows

The robot is the `tiago` individual of `know.owl`. The scene contains five
other individuals that already exist in that file: `MainTable01`,
`smallTable02`, `box01`, `scheweppes` (a `Can`) and `wineGlass`. No ontology
classes, properties or individuals were added for this example.

1. **Scene from knowledge.** Object sizes (`diameter`, `height`, `Length`,
   `width`) and colours are read from the ontology and used to build the
   MuJoCo bodies.
2. **Robot knowledge.** `tiago hasPart arm` (`Arm`), `gripper` (`TwoFinger`)
   and `mobileBase`. The script checks that the simulated robot has arm
   joints, two finger joints and wheel joints.
3. **Perception.** Object labels and poses are read from the simulation state.
4. **Sensing knowledge.** `tiago hasSensorDevice tiagoCam` and `RFID`.
   `tiagoCam` is a `3Dcamera` with `sense image`, `minDistance 0.1` and
   `maxDistance 5.0`; every object is checked to be within that range of the
   TIAGo head camera. `RFID` (`sense rssi`, range 0.1 to 2.0) has no
   counterpart in the MuJoCo model and is only printed. `cameraFixed01` has
   `sense MainTable01` and `sense smallTable02` with range 0.1 to 1.5; the
   fixed scene camera of the same name (also used for the video) is checked
   against that range.
5. **Decision.** For every perceived object the ontology is queried:

   | object | PMK answer | decision |
   |---|---|---|
   | `MainTable01` | `hasManConstrains fixed` | do not grasp |
   | `smallTable02` | no `hasManConstrains` | do not grasp |
   | `box01` | no `hasManConstrains` | do not grasp |
   | `scheweppes` | `hasManConstrains freeManipulatable`, `hasActionConstrains AtMiddle` with `AtMiddle 7.0`, `hasPlacementRoom smallTable02`, `diameter 5.5` | grasp 7 cm above its base, place on `smallTable02` |
   | `wineGlass` | `freeManipulatable`, but no `hasPlacementRoom` | leave |

   An object is moved only if it is `freeManipulatable`, fits the gripper,
   has a grasp-height value, and has a `hasPlacementRoom` that is present in
   the scene and not listed in its `canNotPlaceOn`.
6. **Execution.** TIAGo does a side grasp at the ontology grasp height, lifts
   the can and places it on `smallTable02`.
7. **Verification.** The script checks the result numerically and prints
   `PASS` or `FAIL` (exit code 0 or 1).

## Run

```bash
pip install -r mujoco_example/requirements.txt
python mujoco_example/run.py                    # headless, a few seconds
python mujoco_example/run.py --record out.mp4   # also write a video
mjpython mujoco_example/run.py --view           # interactive viewer
```

On macOS the viewer needs `mjpython` (installed with the `mujoco` package)
instead of `python`. The TIAGo model is `pal_tiago/tiago_position.xml` from
MuJoCo Menagerie; `robot_descriptions` clones Menagerie into its cache on first
use. SWI-Prolog and ROS are not needed.

## Expected output

```
[PMK] loaded know.owl: 1397 triples

[PMK robot] tiago hasPart:
  arm (Arm) -> present in the MuJoCo model
  gripper (TwoFinger) -> present in the MuJoCo model
  mobileBase (mobileBase) -> present in the MuJoCo model

[perception] objects in the scene (ground-truth simulation state):
  MainTable01   type=Table     color=white   size_cm={'height': 99.5, 'Length': 76.5, 'width': 89.5}  pos=[0.952 0.    0.497]
  smallTable02  type=Table     color=black   size_cm={'height': 12.5, 'Length': 40.5, 'width': 30.0}  pos=[0.8   0.2   1.057]
  box01         type=Box       color=yellow  size_cm={'height': 15.0, 'Length': 30.0, 'width': 30.0}  pos=[ 1.12 -0.22  1.07]
  scheweppes    type=Can       color=yellow  size_cm={'diameter': 5.5, 'height': 15.0}  pos=[ 0.72 -0.2   1.07]
  wineGlass     type=wineGlass color=crystal size_cm={'diameter': 5.0, 'height': 20.0}  pos=[1.12  0.22  1.095]

[PMK sensing] tiago hasSensorDevice (sense, minDistance, maxDistance):
  RFID: senses rssi, range [0.1, 2.0] m -> not simulated
  tiagoCam: senses image, range [0.1, 5.0] m; head camera to objects 0.51 .. 0.92 m -> all in range
  cameraFixed01 sense MainTable01: range [0.1, 1.5] m, simulated camera at 1.44 m -> in range
  cameraFixed01 sense smallTable02: range [0.1, 1.5] m, simulated camera at 1.16 m -> in range

[PMK decision]
  MainTable01   hasManConstrains fixed -> do not grasp
  smallTable02  no hasManConstrains asserted -> do not grasp
  box01         no hasManConstrains asserted -> do not grasp
  scheweppes    freeManipulatable, grasp AtMiddle at 7.0 cm, hasPlacementRoom smallTable02 -> MOVE
  wineGlass     freeManipulatable, fits gripper, no hasPlacementRoom -> leave

[plan] pick scheweppes at 7.0 cm above its base (AtMiddle), place on smallTable02

[verification] simulated time 16.5 s
  [ok] motion completed without IK error
  [ok] simulated robot has the parts PMK lists for tiago
  [ok] sensors in PMK range
  [ok] base stationary (moved < 0.002 m)  (0.00035 m)
  [ok] scheweppes held by both fingers after lift  (fingers in contact: 2)
  [ok] scheweppes lifted >= 0.10 m  (max lift 0.176 m)
  [ok] scheweppes on smallTable02 (p.pl-style test)  (final pos [0.751 0.152 1.195], smallTable02 at [0.8   0.2   1.057])
  [ok] scheweppes upright and at rest  (tilt 0.03 deg, speed 0.0053)
  [ok] smallTable02 displaced < 0.01 m  (0.0000 m)
  [ok] robot touched nothing except scheweppes  (contacts with other bodies: none)
  [ok] MainTable01 untouched (moved < 0.005 m)  (0.00000 m; hasManConstrains fixed)
  [ok] box01 untouched (moved < 0.005 m)  (0.00000 m; no hasManConstrains asserted)
  [ok] wineGlass untouched (moved < 0.005 m)  (0.00000 m; freeManipulatable, fits gripper, no hasPlacementRoom)

PASS: PMK selected scheweppes; it was moved to smallTable02
```

Small numeric differences between platforms are possible.

## Python queries and the Prolog predicates they correspond to

SWI-Prolog is not used. `pmk_queries.py` reads the same triples with rdflib.

| Python (`pmk_queries.py`) | Prolog in `PMK/interfaceprologcpp/prolog/` | Notes |
|---|---|---|
| `PMK.find_subclass` | `find_subclass/2` in `pmk.pl` | `rdfs:subClassOf+` |
| `PMK.individuals_of`, `PMK.artifact_type` | `rdfs_individual_of/2` as used in `pmk.pl` and `knowledge-test.pl` | type plus subclass closure |
| `PMK.find_dimension` | `find_dimension/4` in `pmk.pl` | The Prolog predicate requires `diameter`, `height` and `Length` together; no individual in `know.owl` has all three, so the Python version treats each as optional and also reads `width`. |
| `PMK.find_manip_const`, `PMK.object_classification` | `find_manip_const/2`, `object_classification/3` in `knowledge-test.pl` | Those predicates use `has-manipConst` and `ManipulatableObject`, which are not in `know.owl`. The Python version reads `hasManConstrains` (`fixed` / `freeManipulatable`). |
| `PMK.find_color` | `find_color/2` in `knowledge-test.pl` | Reads the colour data properties of `know.owl` instead of `has-color`. |
| `PMK.find_action_const`, `PMK.placement_rooms`, `PMK.can_not_place_on`, `PMK.sensors_for`, `PMK.sensed_by`, `PMK.robot_parts`, `PMK.sensor_devices` | none; equivalent to `rdf_has/3` lookups | `hasActionConstrains`, `hasPlacementRoom`, `canNotPlaceOn`, `sense`, `isSensedBy`, `hasPart`, `hasSensorDevice`, `minDistance`, `maxDistance` |
| `on` | `on` and `in_ContGeneric_at_time/3` in `p.pl` | Same axis-aligned extent comparison with 0.05 tolerance, applied to simulation poses, plus a surface-contact check. |

## Robot model and simulation settings

These are set in `run.py` and are not ontology content.

- **Base.** The mobile base does not drive. `base_link` is welded to the world
  with an equality constraint; the wheel actuators are left at zero.
- **Torso.** `torso_lift_joint` is held at 0.10 m (range 0 to 0.35 m). This
  height was chosen offline: of the heights tried, it left the most joint-limit
  margin for a collision-free horizontal grasp on the 99.5 cm table.
- **Arm.** The 7 arm joints follow waypoints from damped least-squares IK,
  seeded from a fixed ready posture. The hand approaches horizontally, along
  the shoulder-to-object direction rotated by 0.5 rad. Both values were chosen
  offline for joint-limit margin and clearance.
- **Gripper collision.** In the Menagerie model each finger collides with the
  convex hull of its whole mesh (mounting bracket and pad). The two hulls form
  a wedge that pushed the can out of the grasp. The example disables collision
  on the finger meshes and adds one collision box per finger over the pad part
  of the mesh (half size 4.1 x 27.5 x 48.1 mm). The meshes remain as visuals.
  Pad-to-pad opening is 0.09 m from the joint range.
- **Contact model.** Elliptic friction cones with `impratio 10`. With the
  model defaults (pyramidal, `impratio 1`) the 0.35 kg can crept downwards
  between the fingers and was dropped. Friction coefficients are the defaults
  (1.0) and the gripper actuators are unchanged (5.2 N force limit per finger).
- **Masses.** Can 0.35 kg, wine glass 0.2 kg, box 2 kg, small table 3 kg,
  main table 25 kg.

## Limits

- **Units are an assumption.** `know.owl` does not state units. Object sizes
  are read as centimetres and sensor ranges as metres. Individuals such as
  `Cup` use other magnitudes and are not used here.
- **Perception is ground truth.** Object identity and pose come from the
  simulation state. The cameras are only used for the range checks and the
  video. The ontology states `isSensedBy tiagoCam` for `can01`, `can02`,
  `can03` and `fileCabinet01`, not for the objects in this scene; the range
  check applies the `tiagoCam` limits to the scene objects anyway.
- **`tiago` is typed `Agent` in `know.owl`.** The class `Tiago` exists but has
  no individuals.
- **Layout is not from the ontology.** Object positions are set in `run.py`.
  `smallTable02` (12.5 cm high) is placed on `MainTable01`; only
  `box01 On MainTable01` is stated in the ontology.
- **The decision rules are in Python** (`decide()` in `run.py`), not in
  Prolog or an OWL reasoner. Only asserted triples and the subclass /
  sub-property closure are used.
- **The grasp is a side grasp** computed from the object pose and the
  ontology grasp height. The `GraspingPose` matrix individual `graspPose` in
  `know.owl` is not used.
- **No motion planning and no navigation.** Collisions are not avoided by
  planning; the run fails if the robot touches anything other than the
  selected object. The layout, torso height and approach angle were tuned
  together, so other object positions may not be reachable.
- `wineGlass` is drawn as three cylinders inside its ontology bounding size.
- The TIAGo model path is resolved with `robot_descriptions._cache.clone_to_cache`,
  an internal helper of `robot_descriptions` (tested with version 3.4.0),
  because that package has no module for the single-arm TIAGo.
- Only `know.owl` is loaded. `pmk.owl` and `mod.owl` import
  `.../untitled-ontology-59`, which `catalog-v001.xml` maps back to `pmk.owl`
  and which is not otherwise in the repository; they are not needed here.
  `know.owl` reuses some names as class, individual and property at once
  (for example `AtMiddle`, `RFID`); rdflib reads it without changes.
