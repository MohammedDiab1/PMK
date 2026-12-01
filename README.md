# PMK

Perception and Manipulation Knowledge (PMK) is an ontology framework for
autonomous robot perception and manipulation. It is intended for people who
work on knowledge-based robot manipulation planning and want an OWL knowledge
base, with Prolog queries over it, that describes objects, robots and sensors.

## Quick start

The repository includes a simulation example that needs only Python: a PAL
TIAGo robot in MuJoCo queries the PMK ontology to decide which object on a
table to pick, at what height to grasp it and where to place it. ROS and
SWI-Prolog are not required for it.

```bash
git clone https://github.com/MohammedDiab1/PMK.git
cd PMK
python3 -m venv .venv && source .venv/bin/activate
pip install -r mujoco_example/requirements.txt
python mujoco_example/run.py
```

The script runs headless. It prints the objects it perceives, what the ontology
says about each one, the resulting plan (pick the can `scheweppes` 7 cm above
its base and place it on `smallTable02`), and a list of numerical checks. The
last line is `PASS: PMK selected scheweppes; it was moved to smallTable02`, or
a `FAIL` line with a non-zero exit code. The first run downloads the robot
model (MuJoCo Menagerie) through the `robot_descriptions` package.

- Video of one run: [mujoco_example/demo.mp4](mujoco_example/demo.mp4)
- Details, expected output and limits: [mujoco_example/README.md](mujoco_example/README.md)

## Overview

The Perception and Manipulation Knowledge framework (PMK) presents a
standardized ontology framework for autonomous robot perception and
manipulation, which follows the IEEE 1872 standard for representing knowledge
in the robotic domain. An inference mechanism for reasoning over the knowledge
is included, which enhances the planning of manipulation tasks.

The main components are:

- **Ontology (OWL).** `PMK/interfaceprologcpp/owl/know.owl` is the most
  complete file (166 classes, 91 individuals). It describes workspace objects
  (for example tables, cans, a cup, a wine glass, drawers) with their
  dimensions, colours, manipulation constraints (`fixed`, `freeManipulatable`),
  grasp constraints (`AtBottom`, `AtMiddle`, `AtTop`) and placement relations;
  robots and their parts (a `tiago` individual with arm, gripper and mobile
  base; a `YuMi` class); sensors with their ranges (cameras, RFID); actions
  and goals; and spatial relations.
- **Reasoning (SWI-Prolog).** The files in `PMK/interfaceprologcpp/prolog/`
  load an OWL file with the SWI-Prolog semantic web library and define
  predicates that read object properties, classify objects by their
  constraints and evaluate spatial relations.
- **C++ interface (ROS).** `PMK/interfaceprologcpp` is a catkin package that
  embeds SWI-Prolog in C++ so that the Prolog predicates can be called from a
  ROS program.
- **MuJoCo example.** `mujoco_example/` reads `know.owl` from Python and uses
  it to drive a simulated pick-and-place task.

## Repository layout

| Path | Content |
|---|---|
| `README.md` | This file. |
| `mujoco_example/run.py` | Simulation example: scene, decision from the ontology, pick and place, checks. |
| `mujoco_example/pmk_queries.py` | Python (rdflib) queries over `know.owl`, with the Prolog predicate each one corresponds to. |
| `mujoco_example/requirements.txt` | Python dependencies of the example. |
| `mujoco_example/demo.mp4`, `mujoco_example/README.md` | Recorded run and documentation of the example. |
| `PMK/interfaceprologcpp/package.xml`, `CMakeLists.txt` | catkin package `interfaceprologcpp`. |
| `PMK/interfaceprologcpp/owl/` | Ontology files: `know.owl`, `pmk_merged.owl`, `mod.owl`, `pmk.owl` (`PMK_1.owl` and `PMK (2).owl` are identical copies of `pmk.owl`), and the Protégé catalog `catalog-v001.xml`. |
| `PMK/interfaceprologcpp/owl/old-owl/` | Copies of the ontology files other than `know.owl`. |
| `PMK/interfaceprologcpp/prolog/` | Prolog files: `pmk.pl`, `knowledge-test.pl`, `p.pl`, `knowledge.pl`, `test.pl`, `test1.pl`, `int.pl`, plus editor and scratch files (`DEADJOE`, `qt.txt`, `qt1.txt`). |
| `PMK/interfaceprologcpp/prolog/test/` | A second copy of the Prolog files (`test1.pl` differs from the one above). |
| `PMK/interfaceprologcpp/src/`, `include/` | C++ sources: `mainfunction.cpp`, `sensingClient.cpp`, `knowledge.cpp`, `knowledge.h`. |
| `PMK/interfaceprologcpp/srv/KnowInfo.srv` | Service definition. |
| `PMK/interfaceprologcpp/libs/libsensing_client.so` | Prebuilt shared library (Linux x86-64). |
| `PMK/interfaceprologcpp/CMakeLists.txt.user` | Qt Creator project settings. |
| `graph.csv`, `Stt.csv`, `test.csv` | Small data files; no code in the repository reads them. `graph.csv` lists two example situations (action, goal, human, object, robot, task). |

## Original system

### Requirements

As far as the package files show:

- ROS 1 with catkin. `package.xml` uses package format 1 and
  `CMakeLists.txt` requires CMake 2.8.3 or later. The ROS distribution is not
  stated in the repository.
- ROS packages `roscpp`, `roslib`, `std_msgs`, `geometry_msgs` and
  `message_generation` / `genmsg`.
- SWI-Prolog with its C++ interface (`SWI-Prolog.h`, `SWI-cpp.h`), found
  through `pkg-config` as `swipl`, and its semantic web library
  (`semweb/rdf_db`, `semweb/rdfs`).
- Boost (`boost/algorithm/string.hpp` is included by `knowledge.h`).
- A C++11 compiler (`--std=gnu++11`).

The ontology and Prolog files can also be used without ROS, with SWI-Prolog
alone or with any OWL tool. `catalog-v001.xml` is a Protégé catalog file.

### Build

The package directory is `PMK/interfaceprologcpp`. The hard-coded paths in the
sources assume it sits directly in a catkin workspace
(`catkin_ws/src/interfaceprologcpp`), to be built with the usual catkin
tools. The build was not run while preparing this README. `CMakeLists.txt`
defines two targets:

| Target | Type | Source | Purpose |
|---|---|---|---|
| `sensing_client` | shared library, written to `libs/` | `src/sensingClient.cpp` | Defines the foreign Prolog predicate `find_dimension/4` in C++. |
| `prolog_cpp_interface` | executable | `src/mainfunction.cpp` | Starts a SWI-Prolog engine and consults the Prolog file set with `Knowledge::setPath`. |

`src/knowledge.cpp` is not part of either target. It contains a version of
`Knowledge::setKnowledge` that queries `all_object_classification/4`,
`find_manip_const/2` and `find_cont_const/2` and stores the results per object.

`srv/KnowInfo.srv` defines a service with request `string color` and response
`int64 epcUpdate`, `bool status`. Service generation is commented out in
`CMakeLists.txt`, so the service is not built as the files stand.

### Paths to edit

The following absolute paths are written in the sources and must be changed to
match your machine:

| File | Path |
|---|---|
| `prolog/pmk.pl` | `rdf_load('/home/diab/pmk_ws/src/PMK/PMK/interfaceprologcpp/owl/know.owl')` |
| `prolog/knowledge-test.pl` | `rdf_load('/home/diab/catkin_ws/src/interfaceprologcpp/owl/pmk.owl')` |
| `src/mainfunction.cpp` | `setPath("home/diab/catkin_ws/src/interfaceprologcpp/prolog/knowledge.pl")` |

### Run

There are no launch files and the repository gives no run instructions. The
entry point of the C++ side is the `prolog_cpp_interface` executable, which
consults the Prolog file named in `mainfunction.cpp`. The Prolog files can
also be consulted directly in SWI-Prolog once the `rdf_load` path has been
edited; this loads the ontology and makes the predicates below available.

### Prolog predicates

| File | Predicates | What they do |
|---|---|---|
| `pmk.pl` | `find_subclass/2` | Subclasses of a class. |
| `pmk.pl` | `find_dimension/4`, `find_ManProperties/7` | Read `diameter`, `height`, `Length` (and `Color`, `InteractionParameter`, `mass`) of an artifact. |
| `pmk.pl` | `rdf_instance_from_class/2`, `rdf_instance_from_class/3`, `rdf_unique_id/2` | Create a new individual of a class with a unique name. |
| `pmk.pl` | `assert_objPose/0` | Reads a quaternion from the console; the comments say the values are to be replaced by `ar_track_alvar` poses. |
| `knowledge-test.pl` | `find_dimension/4`, `find_physical_attributes/4`, `find_alignment/2`, `find_color/2`, `find_shape/2` | Read data and object properties of an object. |
| `knowledge-test.pl` | `find_cont_const/2`, `find_manip_const/2` | Contact and manipulation constraints of a manipulatable object. |
| `knowledge-test.pl` | `object_classification/3`, `all_object_classification/4` | Classify objects as freely manipulatable or constraint oriented. |
| `knowledge-test.pl` | `min_force_comp/2` | Minimum force to move an object (friction x mass x 9.8). |
| `p.pl` | `in_ContGeneric/2`, `in_ContGeneric/3`, `in_ContGeneric_at_time/3`, `on_the_left/0`, `on_the_right/0`, `on/0`, `objectAtPoint2D/3`, `objectAtPoint2D/4` | Qualitative spatial relations, following the KnowRob approach according to the file's comments. |

`pmk.pl` works on `know.owl`. `knowledge-test.pl` uses property names
(`has-manipConst`, `has-contConst`, `widthOfObject`, ...) that are not present
in the OWL files of this repository, so it needs the ontology version it was
written for.

### Robots and sensors named in the ontology

`know.owl` contains a `tiago` individual with the sensor devices `tiagoCam`
and `RFID`, the classes `Tiago`, `YuMi`, `Arm`, `Gripper`, `TwoFinger` and
`mobileBase`, fixed and attached 2D cameras, and RFID components (reader,
antenna, tags). The repository does not contain drivers or launch files for
this hardware.

## Status and limitations

- The MuJoCo example was verified on 1 December 2026 from a fresh clone in a clean virtual environment (macOS arm64, Python 3.11, mujoco 4.1.0, installed from `mujoco_example/requirements.txt`): the headless run and the `--record` run both pass. With the viewer (`mjpython mujoco_example/run.py --view`) it was run once and passed.
- The ontology, Prolog files and C++ interface are research code written for
  ROS 1 and SWI-Prolog.
- In the environment used to prepare the MuJoCo example, only the Python
  example was run. The catkin package was not built, and the Prolog files were
  not executed, because ROS and SWI-Prolog were not installed there.
- The absolute paths listed above must be edited before the Prolog or C++ code
  can load the ontology.
- `know.owl` does not state units for object dimensions or sensor ranges.
- The MuJoCo example evaluates its queries in Python with rdflib rather than
  in Prolog, uses ground-truth object poses from the simulator, and has its
  own list of limits in [mujoco_example/README.md](mujoco_example/README.md).

## License

No license is specified. There is no LICENSE file, and the `license` field of
`PMK/interfaceprologcpp/package.xml` is `TODO`.

## Author

[Mohammed Diab](https://github.com/MohammedDiab1)
