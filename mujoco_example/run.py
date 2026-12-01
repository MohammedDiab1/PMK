"""PMK + MuJoCo example: a PAL TIAGo tidies a table using PMK knowledge.

The scene objects are individuals of PMK/interfaceprologcpp/owl/know.owl
(MainTable01, smallTable02, box01, scheweppes, wineGlass) and the robot is the
`tiago` individual of the same file. Object sizes are read from the ontology.
For every perceived object the robot asks the ontology for its manipulation
constraint, grasp constraint and placement room, and from the answers decides
which object to move, where to hold it and where to put it.

Run:  python mujoco_example/run.py [--record out.mp4] [--view]
Exit code 0 on PASS, 1 on FAIL.
"""
import argparse
import os
import sys
import time

import mujoco
import numpy as np
from robot_descriptions._cache import clone_to_cache

from pmk_queries import PMK, KNOW_OWL, on

# know.owl gives no units. The object sizes used here (e.g. can 5.5 x 15.0,
# table height 99.5) are read as centimetres, sensor ranges (0.1 .. 5.0) as metres.
CM = 0.01

ROBOT = "tiago"              # individual in know.owl
ROBOT_CAMERA = "tiagoCam"    # its camera in know.owl; `head_camera` in the model
FIXED_CAMERA = "cameraFixed01"   # a 2Dcamera individual in know.owl

# --- TIAGo model (MuJoCo Menagerie, pal_tiago) ------------------------------
ARM_JOINTS = [f"arm_{i}_joint" for i in range(1, 8)]
FINGER_JOINTS = ["gripper_left_finger_joint", "gripper_right_finger_joint"]
FINGER_OPEN, FINGER_CLOSED = 0.045, 0.0     # per finger, metres
GRIPPER_MAX_OPENING = 2 * FINGER_OPEN       # pad-to-pad distance when open
# Collision box for each finger pad, in the finger body frame (centre, half
# size), taken from the pad part of the finger mesh. See build_model().
PAD_CENTRE = np.array([0.0041, 0.0025, -0.1706])   # right finger; left is mirrored in x, y
PAD_HALF = [0.0041, 0.0275, 0.0481]
GRIPPER_MARGIN = 0.01
TCP_OFFSET = 0.25            # arm_7_link frame -> grasp point between the fingers
TORSO_LIFT = 0.10            # torso_lift_joint target, metres (range 0 .. 0.35)
HEAD_TILT = -0.6             # head_2_joint, looks down at the table
# Start/rest arm posture: hand horizontal, in front of the table edge. Also the
# IK seed for the side grasp.
ARM_READY = np.array([0.1329, 0.2087, -2.8242, 1.806, -0.0403, -1.2458, 0.4445])
# The hand approaches along the shoulder->object direction rotated by this yaw.
APPROACH_YAW = 0.5

# --- Scene layout: chosen for this example, not taken from the ontology. -----
# name -> (x, y, what it stands on). Only "box01 On MainTable01" is in know.owl.
LAYOUT = {
    "MainTable01": (0.9525, 0.0, "floor"),
    "smallTable02": (0.80, 0.20, "MainTable01"),
    "box01": (1.12, -0.22, "MainTable01"),
    "scheweppes": (0.72, -0.20, "MainTable01"),
    "wineGlass": (1.12, 0.22, "MainTable01"),
}
SIM_MASS = {"MainTable01": 25.0, "smallTable02": 3.0, "box01": 2.0,
            "scheweppes": 0.35, "wineGlass": 0.2}   # kg, not in the ontology
CAMERA_POS = np.array([0.35, 1.10, 1.70])
CAMERA_TARGET = np.array([0.50, 0.0, 0.72])
# Rendering colours for the colour names stored in know.owl.
RGBA = {"white": [0.92, 0.92, 0.9, 1], "black": [0.15, 0.15, 0.17, 1],
        "yellow": [0.95, 0.8, 0.1, 1], "crystal": [0.75, 0.9, 1.0, 0.55],
        "red": [0.8, 0.1, 0.1, 1], "green": [0.1, 0.6, 0.2, 1]}
# The TIAGo model's default geom class does not collide (contype 0); scene
# geoms are added with explicit collision bits.
SOLID = {"contype": 1, "conaffinity": 1}
MOVE_TOL = 0.005   # metres: an object that moved less than this is "untouched"


def tiago_mjcf():
    """Path of the Menagerie TIAGo model in the robot_descriptions cache."""
    path = os.path.join(clone_to_cache("mujoco_menagerie"), "pal_tiago", "tiago_position.xml")
    if not os.path.exists(path):
        raise FileNotFoundError(f"TIAGo model not found at {path}")
    return path


# ------------------------------------------------------------------ knowledge
def query_knowledge(kb, names):
    """Ask PMK about every scene object. Returns name -> dict of answers."""
    info = {}
    for name in names:
        iri = kb.resolve(name)
        if iri is None:
            info[name] = None
            continue
        obj_type, const = kb.object_classification(iri)
        info[name] = {
            "types": kb.artifact_type(iri),
            "dims": kb.find_dimension(iri),
            "color": kb.find_color(iri),
            "classification": obj_type,
            "manip_const": const,
            "action_const": kb.find_action_const(iri),
            "placement_rooms": kb.placement_rooms(iri),
            "can_not_place_on": kb.can_not_place_on(iri),
            "sensors": kb.sensors_for(iri),
            "sensed_by": kb.sensed_by(iri),
        }
    return info


def bbox_dims(k):
    """Bounding box (x, y, z) in metres from the ontology dimensions."""
    d = k["dims"]
    if "diameter" in d:
        return np.array([d["diameter"], d["diameter"], d["height"]]) * CM
    return np.array([d["Length"], d["width"], d["height"]]) * CM


def decide(info, perceived):
    """Turn the ontology answers into one pick-and-place plan (or none)."""
    decisions, plans = {}, []
    for name in perceived:
        k = info[name]
        if k is None:
            decisions[name] = "not in the ontology -> leave"
            continue
        if k["manip_const"] == "fixed":
            decisions[name] = "hasManConstrains fixed -> do not grasp"
            continue
        if k["manip_const"] != "freeManipulatable":
            decisions[name] = "no hasManConstrains asserted -> do not grasp"
            continue
        width = k["dims"].get("diameter", k["dims"].get("width")) * CM
        if width > GRIPPER_MAX_OPENING - GRIPPER_MARGIN:
            decisions[name] = f"freeManipulatable but {width:.3f} m wide -> does not fit gripper"
            continue
        rooms = [r for r in k["placement_rooms"]
                 if r in perceived and r not in k["can_not_place_on"]]
        if not rooms:
            decisions[name] = "freeManipulatable, fits gripper, no hasPlacementRoom -> leave"
            continue
        valued = [(c, v) for c, _cls, v in k["action_const"] if v is not None]
        if not valued:
            decisions[name] = "no grasp height (hasActionConstrains value) -> leave"
            continue
        const, value = valued[0]
        decisions[name] = (f"freeManipulatable, grasp {const} at {value} cm, "
                           f"hasPlacementRoom {rooms[0]} -> MOVE")
        plans.append({"object": name, "grasp_const": const,
                      "grasp_height": value * CM, "target": rooms[0]})
    return decisions, plans


# ---------------------------------------------------------------------- scene
def add_object(spec, name, k, pos):
    """Add a free body whose shape is built from the ontology type and size.
    The body frame is the bounding-box centre."""
    G = mujoco.mjtGeom
    dx, dy, dz = bbox_dims(k)
    body = spec.worldbody.add_body(name=name, pos=pos)
    body.add_freejoint()
    mass = SIM_MASS[name]
    rgba = RGBA.get(k["color"], [0.6, 0.6, 0.6, 1])
    types = k["types"]
    if "Table" in types:
        top, leg = min(0.04, dz * 0.3), 0.025
        body.add_geom(**SOLID, type=G.mjGEOM_BOX, size=[dx / 2, dy / 2, top / 2],
                      pos=[0, 0, dz / 2 - top / 2], mass=mass * 0.6, rgba=rgba)
        for sx in (-1, 1):
            for sy in (-1, 1):
                body.add_geom(**SOLID, type=G.mjGEOM_BOX, size=[leg, leg, (dz - top) / 2],
                              pos=[sx * (dx / 2 - leg), sy * (dy / 2 - leg), -top / 2],
                              mass=mass * 0.1, rgba=rgba)
    elif "wineGlass" in types:
        r = dx / 2
        body.add_geom(**SOLID, type=G.mjGEOM_CYLINDER, size=[r, 0.003, 0], pos=[0, 0, -dz / 2 + 0.003],
                      mass=mass * 0.4, rgba=rgba)
        body.add_geom(**SOLID, type=G.mjGEOM_CYLINDER, size=[0.005, dz * 0.25, 0],
                      pos=[0, 0, -dz / 2 + 0.006 + dz * 0.25], mass=mass * 0.1, rgba=rgba)
        bowl = (dz - 0.006 - dz * 0.5) / 2
        body.add_geom(**SOLID, type=G.mjGEOM_CYLINDER, size=[r, bowl, 0], pos=[0, 0, dz / 2 - bowl],
                      mass=mass * 0.5, rgba=rgba)
    elif "diameter" in k["dims"]:
        body.add_geom(**SOLID, type=G.mjGEOM_CYLINDER, size=[dx / 2, dz / 2, 0], mass=mass, rgba=rgba)
    else:
        body.add_geom(**SOLID, type=G.mjGEOM_BOX, size=[dx / 2, dy / 2, dz / 2], mass=mass, rgba=rgba)


def look_at_quat(pos, target):
    z = pos - target
    z /= np.linalg.norm(z)
    x = np.cross([0, 0, 1.0], z)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    quat = np.zeros(4)
    mujoco.mju_mat2Quat(quat, np.column_stack([x, y, z]).flatten())
    return quat


def build_model(info):
    G = mujoco.mjtGeom
    spec = mujoco.MjSpec.from_file(tiago_mjcf())
    for key in list(spec.keys):
        spec.delete(key)
    # Elliptic friction cones with a higher impedance ratio stop the slow slip of
    # the held can that the default (pyramidal, impratio 1) contact model shows.
    spec.option.cone = mujoco.mjtCone.mjCONE_ELLIPTIC
    spec.option.impratio = 10
    wb = spec.worldbody
    spec.body("arm_7_link").add_site(name="tcp", pos=[0, 0, TCP_OFFSET])
    # The Menagerie fingers collide with the convex hull of the whole finger mesh
    # (mounting bracket + pad), which forms a wedge that pushes a round object
    # out of the grasp. Collide with a box on the pad instead; the mesh stays
    # as the visual.
    for name, sign in (("gripper_right_finger_link", 1), ("gripper_left_finger_link", -1)):
        finger = spec.body(name)
        for geom in finger.geoms:
            geom.contype, geom.conaffinity = 0, 0
        finger.add_geom(**SOLID, type=G.mjGEOM_BOX, group=3, size=PAD_HALF,
                        pos=PAD_CENTRE * [sign, sign, 1])
    # The mobile base is kept in place by welding base_link to the world.
    weld = spec.add_equality(name="base_hold", type=mujoco.mjtEq.mjEQ_WELD,
                             objtype=mujoco.mjtObj.mjOBJ_BODY,
                             name1="base_link", name2="world")
    weld.data[:] = 0
    weld.data[10] = 1.0   # torque scale; zero relative pose = use the initial pose

    wb.add_geom(**SOLID, name="floor", type=G.mjGEOM_PLANE, size=[10, 10, 0.1], rgba=[0.45, 0.5, 0.55, 1])
    wb.add_light(pos=[0.5, 0.3, 3.5], dir=[0, 0, -1], diffuse=[0.7, 0.7, 0.7])
    wb.add_light(pos=[0.0, 2.0, 2.5], dir=[0.2, -0.8, -0.6], diffuse=[0.4, 0.4, 0.4])
    wb.add_camera(name=FIXED_CAMERA, pos=CAMERA_POS,
                  quat=look_at_quat(CAMERA_POS, CAMERA_TARGET), fovy=68)

    tops = {"floor": 0.0}
    for name, (x, y, support) in LAYOUT.items():
        dz = bbox_dims(info[name])[2]
        z = tops[support] + dz / 2 + 0.001
        tops[name] = tops[support] + dz
        add_object(spec, name, info[name], [x, y, z])
    return spec.compile()


# --------------------------------------------------------------------- robot
class Sim:
    def __init__(self, model, object_names, record=None, view=False):
        m = self.m = model
        self.d = mujoco.MjData(model)
        self.ik_d = mujoco.MjData(model)
        self.tcp = model.site("tcp").id
        self.arm_q = np.array([m.joint(j).qposadr[0] for j in ARM_JOINTS])
        self.arm_v = np.array([m.joint(j).dofadr[0] for j in ARM_JOINTS])
        self.arm_lim = np.array([m.joint(j).range for j in ARM_JOINTS])
        self.finger_q = np.array([m.joint(j).qposadr[0] for j in FINGER_JOINTS])
        act_of = {m.joint(m.actuator_trnid[a, 0]).name: a for a in range(m.nu)}
        self.arm_c = np.array([act_of[j] for j in ARM_JOINTS])
        self.finger_c = np.array([act_of[j] for j in FINGER_JOINTS])
        self.obj_id = {n: m.body(n).id for n in object_names}
        self.base_id = m.body("base_link").id
        self.robot_ids = np.array([b for b in range(m.nbody) if m.body_rootid[b] == self.base_id])
        self.finger_ids = {m.body("gripper_left_finger_link").id,
                           m.body("gripper_right_finger_link").id}
        self.floor = m.geom("floor").id
        self.touched = {}        # body name -> number of steps in contact with the robot
        self.max_z = {n: -np.inf for n in object_names}
        self.renderer = self.writer = self.viewer = None
        self._nframes = 0
        if record:
            import imageio
            self.renderer = mujoco.Renderer(model, 480, 640)
            self.writer = imageio.get_writer(record, fps=25, quality=5, macro_block_size=16)
        if view:
            from mujoco import viewer as mj_viewer
            self.viewer = mj_viewer.launch_passive(model, self.d)
        # Initial posture: arm ready, gripper open, torso and head at their targets.
        targets = dict(zip(ARM_JOINTS, ARM_READY))
        targets.update({j: FINGER_OPEN for j in FINGER_JOINTS})
        targets.update({"torso_lift_joint": TORSO_LIFT, "head_2_joint": HEAD_TILT})
        for joint, value in targets.items():
            self.d.qpos[m.joint(joint).qposadr[0]] = value
            self.d.ctrl[act_of[joint]] = value
        mujoco.mj_forward(model, self.d)
        self.base_start = self.d.xpos[self.base_id].copy()

    # -- state
    def pos(self, name):
        return self.d.xpos[self.obj_id[name]].copy()

    def tilt_deg(self, name):
        zaxis = self.d.xmat[self.obj_id[name]].reshape(3, 3)[:, 2]
        return float(np.degrees(np.arccos(np.clip(zaxis[2], -1, 1))))

    def shoulder_xy(self):
        return self.d.xpos[self.m.body("arm_1_link").id][:2].copy()

    def fingers_on(self, name):
        """Number of fingers currently in contact with body `name`."""
        bodies = self.m.geom_bodyid[self.d.contact.geom[: self.d.ncon]].reshape(-1, 2)
        target = self.obj_id[name]
        hit = set()
        for b1, b2 in bodies:
            if b1 == target and b2 in self.finger_ids:
                hit.add(b2)
            if b2 == target and b1 in self.finger_ids:
                hit.add(b1)
        return len(hit)

    # -- stepping
    def step(self, n=1):
        for _ in range(n):
            mujoco.mj_step(self.m, self.d)
            geoms = self.d.contact.geom[: self.d.ncon].reshape(-1, 2)
            bodies = self.m.geom_bodyid[geoms]
            is_robot = np.isin(bodies, self.robot_ids)
            on_floor = (geoms == self.floor).any(axis=1)   # wheels stand on the floor
            for row in np.nonzero((is_robot[:, 0] != is_robot[:, 1]) & ~on_floor)[0]:
                other = bodies[row][~is_robot[row]][0]
                nm = self.m.body(self.m.body_rootid[other]).name
                self.touched[nm] = self.touched.get(nm, 0) + 1
            for nm, bid in self.obj_id.items():
                self.max_z[nm] = max(self.max_z[nm], self.d.xpos[bid][2])
            if self.writer is not None and self.d.time * 25 >= self._nframes:
                self.renderer.update_scene(self.d, camera=FIXED_CAMERA)
                self.writer.append_data(self.renderer.render())
                self._nframes += 1
            if self.viewer is not None:
                self.viewer.sync()
                time.sleep(self.m.opt.timestep)

    def close(self):
        if self.writer is not None:
            self.writer.close()
        if self.viewer is not None:
            self.viewer.close()

    # -- kinematics
    def ik(self, pos, rot, q0, iters=400, damping=1e-2):
        """Damped least-squares IK of the 7 arm joints for the tcp site.
        Returns (q, pos_err, rot_err)."""
        m, d = self.m, self.ik_d
        d.qpos[:] = self.d.qpos
        q = np.array(q0, dtype=float)
        jacp, jacr = np.zeros((3, m.nv)), np.zeros((3, m.nv))
        for _ in range(iters):
            d.qpos[self.arm_q] = q
            mujoco.mj_kinematics(m, d)
            mujoco.mj_comPos(m, d)
            cur = d.site_xmat[self.tcp].reshape(3, 3)
            e_pos = pos - d.site_xpos[self.tcp]
            e_rot = 0.5 * sum(np.cross(cur[:, i], rot[:, i]) for i in range(3))
            err = np.concatenate([e_pos, e_rot])
            if np.linalg.norm(e_pos) < 1e-4 and np.linalg.norm(e_rot) < 1e-3:
                break
            mujoco.mj_jacSite(m, d, jacp, jacr, self.tcp)
            J = np.vstack([jacp, jacr])[:, self.arm_v]
            dq = J.T @ np.linalg.solve(J @ J.T + damping * np.eye(6), err)
            q = np.clip(q + np.clip(dq, -0.2, 0.2), self.arm_lim[:, 0], self.arm_lim[:, 1])
        return q, float(np.linalg.norm(e_pos)), float(np.linalg.norm(e_rot))

    # -- motion
    def move_joints(self, q_goal, duration):
        q_start = self.d.ctrl[self.arm_c].copy()
        steps = max(1, int(duration / self.m.opt.timestep))
        for i in range(1, steps + 1):
            s = 0.5 - 0.5 * np.cos(np.pi * i / steps)
            self.d.ctrl[self.arm_c] = q_start + s * (q_goal - q_start)
            self.step()

    def move_line(self, p_goal, rot, duration, segments=20):
        """Straight tool-point motion from the current commanded pose to p_goal."""
        self.ik_d.qpos[:] = self.d.qpos
        self.ik_d.qpos[self.arm_q] = self.d.ctrl[self.arm_c]
        mujoco.mj_kinematics(self.m, self.ik_d)
        p_start = self.ik_d.site_xpos[self.tcp].copy()
        q = self.d.ctrl[self.arm_c].copy()
        for i in range(1, segments + 1):
            q, ep, er = self.ik(p_start + (p_goal - p_start) * i / segments, rot, q)
            if ep > 2e-3 or er > 2e-2:
                raise RuntimeError(f"IK failed on line segment (pos err {ep:.4f}, rot err {er:.4f})")
            self.move_joints(q, duration / segments)

    def gripper(self, value, duration=1.0):
        self.d.ctrl[self.finger_c] = value
        self.step(int(duration / self.m.opt.timestep))

    def wait(self, duration):
        self.step(int(duration / self.m.opt.timestep))


def side_grasp_rot(direction):
    """Hand orientation for a horizontal approach along `direction`:
    arm_7 z along the approach, fingers (arm_7 y) closing horizontally."""
    z = np.array([direction[0], direction[1], 0.0])
    z /= np.linalg.norm(z)
    y = np.cross(z, [0, 0, 1.0])
    x = np.cross(y, z)
    return np.column_stack([x, y, z])


def approach_dir(shoulder_xy, point):
    v = np.asarray(point[:2]) - shoulder_xy
    a = np.arctan2(v[1], v[0]) + APPROACH_YAW
    return np.array([np.cos(a), np.sin(a), 0.0])


def pick_and_place(sim, plan, info):
    """Side grasp at the ontology grasp height, then place on the target."""
    obj, target = plan["object"], plan["target"]
    obj_dims, tgt_dims = bbox_dims(info[obj]), bbox_dims(info[target])
    h = plan["grasp_height"]
    shoulder = sim.shoulder_xy()

    # Grasp: horizontal approach, fingers at the ontology grasp height.
    p_obj = sim.pos(obj)
    grasp = np.array([p_obj[0], p_obj[1], p_obj[2] - obj_dims[2] / 2 + h])
    d1 = approach_dir(shoulder, p_obj)
    rot1 = side_grasp_rot(d1)
    q_pre, ep, er = sim.ik(grasp - 0.12 * d1, rot1, ARM_READY)
    if ep > 2e-3 or er > 2e-2:
        raise RuntimeError("IK failed for pre-grasp pose")
    sim.move_joints(q_pre, 2.0)
    sim.move_line(grasp, rot1, 1.5)
    sim.gripper(FINGER_CLOSED)
    sim.move_line(grasp + np.array([0, 0, 0.12]), rot1, 1.5)
    held = sim.fingers_on(obj)

    # Place: near the edge of the target that faces the approach direction.
    p_tgt = sim.pos(target)
    d2 = approach_dir(shoulder, p_tgt)
    rot2 = side_grasp_rot(d2)
    inset = min(tgt_dims[0], tgt_dims[1]) / 2 - 0.08
    place_xy = p_tgt[:2] - inset * d2[:2]
    top_z = p_tgt[2] + tgt_dims[2] / 2
    place = np.array([place_xy[0], place_xy[1], top_z + h + 0.004])
    q_above, ep, er = sim.ik(place + np.array([0, 0, 0.05]), rot2, sim.d.ctrl[sim.arm_c])
    if ep > 2e-3 or er > 2e-2:
        raise RuntimeError("IK failed for pre-place pose")
    sim.move_joints(q_above, 3.0)
    sim.move_line(place, rot2, 1.2)
    sim.gripper(FINGER_OPEN)
    sim.move_line(place - 0.12 * d2, rot2, 1.2)
    sim.move_joints(ARM_READY, 2.5)
    sim.wait(1.0)
    return held


# ----------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--record", metavar="OUT.mp4", help="write a video of the run")
    ap.add_argument("--view", action="store_true",
                    help="open the interactive viewer (on macOS run with mjpython)")
    args = ap.parse_args()
    np.set_printoptions(precision=3, suppress=True)

    # 1. Knowledge
    kb = PMK()
    print(f"[PMK] loaded {KNOW_OWL.name}: {len(kb.g)} triples")
    names = list(LAYOUT)
    info = query_knowledge(kb, names)
    missing = [n for n in names if info[n] is None]
    if missing:
        print(f"FAIL: scene objects not found in the ontology: {missing}")
        return 1
    robot_iri = kb.resolve(ROBOT)
    parts = kb.robot_parts(robot_iri)
    devices = kb.sensor_devices(robot_iri)

    # 2. Scene, built from the ontology sizes
    model = build_model(info)
    sim = Sim(model, names, record=args.record, view=args.view)
    sim.wait(0.6)   # let the objects settle

    # 2b. PMK description of the robot against the simulated model
    in_model = {
        "Arm": all(mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, j) >= 0 for j in ARM_JOINTS),
        "TwoFinger": len(sim.finger_ids) == 2,
        "mobileBase": mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, "wheel_left_joint") >= 0,
    }
    print(f"\n[PMK robot] {ROBOT} hasPart:")
    robot_ok = bool(parts)
    for part, cls in parts:
        ok = in_model.get(cls, False)
        robot_ok &= ok
        print(f"  {part} ({cls}) -> {'present in the MuJoCo model' if ok else 'NOT in the model'}")

    # 3. Perception: object labels and poses are read from the simulation state.
    perceived = {n: sim.pos(n) for n in names}
    start = {n: p.copy() for n, p in perceived.items()}
    sim.touched.clear()
    sim.max_z = {n: p[2] for n, p in perceived.items()}
    print("\n[perception] objects in the scene (ground-truth simulation state):")
    for n, p in perceived.items():
        print(f"  {n:13s} type={'/'.join(info[n]['types']):9s} color={info[n]['color']:7s} "
              f"size_cm={info[n]['dims']}  pos={p}")

    # 3b. PMK sensing knowledge: sensor devices of the robot and their ranges.
    sensing_ok = True
    head_cam = sim.d.cam_xpos[model.camera("head_camera").id]
    print(f"\n[PMK sensing] {ROBOT} hasSensorDevice (sense, minDistance, maxDistance):")
    for sensor, what, lo, hi in devices:
        if sensor != ROBOT_CAMERA:
            print(f"  {sensor}: senses {what}, range [{lo}, {hi}] m -> not simulated")
            continue
        dists = {n: float(np.linalg.norm(head_cam - perceived[n])) for n in names}
        ok = all(lo <= v <= hi for v in dists.values())
        sensing_ok &= ok
        print(f"  {sensor}: senses {what}, range [{lo}, {hi}] m; head camera to objects "
              f"{min(dists.values()):.2f} .. {max(dists.values()):.2f} m "
              f"-> {'all in range' if ok else 'OUT OF RANGE'}")
    fixed_cam = sim.d.cam_xpos[model.camera(FIXED_CAMERA).id]
    for n in names:
        for sensor, lo, hi in info[n]["sensors"]:
            top_centre = perceived[n] + [0, 0, bbox_dims(info[n])[2] / 2]
            dist = float(np.linalg.norm(fixed_cam - top_centre))
            ok = sensor == FIXED_CAMERA and lo <= dist <= hi
            sensing_ok &= ok
            print(f"  {sensor} sense {n}: range [{lo}, {hi}] m, "
                  f"simulated camera at {dist:.2f} m -> {'in range' if ok else 'OUT OF RANGE'}")

    # 4. Decision from PMK knowledge
    decisions, plans = decide(info, list(perceived))
    print("\n[PMK decision]")
    for n in names:
        print(f"  {n:13s} {decisions[n]}")
    if len(plans) != 1:
        print(f"FAIL: expected exactly one object to move, got {[p['object'] for p in plans]}")
        sim.close()
        return 1
    plan = plans[0]
    obj, target = plan["object"], plan["target"]
    print(f"\n[plan] pick {obj} at {plan['grasp_height'] * 100:.1f} cm above its base "
          f"({plan['grasp_const']}), place on {target}")

    # 5. Execution
    error, held = None, 0
    try:
        held = pick_and_place(sim, plan, info)
    except RuntimeError as exc:
        error = str(exc)
    sim.close()

    # 6. Numerical verification
    end = {n: sim.pos(n) for n in names}
    others = [n for n in names if n not in (obj, target)]
    moved = {n: float(np.linalg.norm(end[n] - start[n])) for n in names}
    lift = sim.max_z[obj] - start[obj][2]
    is_on = on(end[obj], bbox_dims(info[obj]), end[target], bbox_dims(info[target]))
    speed = float(np.linalg.norm(sim.d.cvel[sim.obj_id[obj]]))
    base_drift = float(np.linalg.norm(sim.d.xpos[sim.base_id] - sim.base_start))
    touched_other = {n: c for n, c in sim.touched.items() if n != obj}
    checks = [
        ("motion completed without IK error", error is None, error or ""),
        (f"simulated robot has the parts PMK lists for {ROBOT}", robot_ok, ""),
        ("sensors in PMK range", sensing_ok, ""),
        ("base stationary (moved < 0.002 m)", base_drift < 0.002, f"{base_drift:.5f} m"),
        (f"{obj} held by both fingers after lift", held == 2, f"fingers in contact: {held}"),
        (f"{obj} lifted >= 0.10 m", lift >= 0.10, f"max lift {lift:.3f} m"),
        (f"{obj} on {target} (p.pl-style test)", is_on,
         f"final pos {end[obj]}, {target} at {end[target]}"),
        (f"{obj} upright and at rest", sim.tilt_deg(obj) < 5 and speed < 0.02,
         f"tilt {sim.tilt_deg(obj):.2f} deg, speed {speed:.4f}"),
        (f"{target} displaced < 0.01 m", moved[target] < 0.01, f"{moved[target]:.4f} m"),
        ("robot touched nothing except " + obj, not touched_other,
         f"contacts with other bodies: {touched_other or 'none'}"),
    ]
    for n in others:
        checks.append((f"{n} untouched (moved < {MOVE_TOL} m)", moved[n] < MOVE_TOL,
                       f"{moved[n]:.5f} m; {decisions[n].split(' -> ')[0]}"))

    print(f"\n[verification] simulated time {sim.d.time:.1f} s")
    passed = True
    for label, ok, detail in checks:
        passed &= bool(ok)
        print(f"  [{'ok' if ok else 'FAIL'}] {label}  ({detail})" if detail
              else f"  [{'ok' if ok else 'FAIL'}] {label}")
    if args.record:
        print(f"\nvideo written to {args.record}")
    print(f"\n{'PASS' if passed else 'FAIL'}: PMK selected {obj}; "
          f"{'it was moved to ' + target if passed else 'see failed checks above'}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
