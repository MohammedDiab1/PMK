"""Python queries over the PMK ontology (know.owl).

SWI-Prolog is not required. The functions below read the same triples that the
Prolog predicates in PMK/interfaceprologcpp/prolog/ read, using rdflib/SPARQL.
The matching Prolog predicate is named in each docstring.
"""
from pathlib import Path

import rdflib
from rdflib import RDF, RDFS

REPO_ROOT = Path(__file__).resolve().parents[1]
# pmk.pl loads this file with rdf_load('/home/diab/.../owl/know.owl').
KNOW_OWL = REPO_ROOT / "PMK" / "interfaceprologcpp" / "owl" / "know.owl"

# know.owl uses two namespaces. pmk.pl registers the first one as sir_pmk.
ONT = rdflib.Namespace("http://www.co-ode.org/ontologies/ont.owl#")
U50 = rdflib.Namespace(
    "http://www.semanticweb.org/mohammed.sharafeldeen/ontologies/2018/4/"
    "untitled-ontology-50#"
)
NAMESPACES = {"ont": ONT, "u50": U50, "rdf": RDF, "rdfs": RDFS}


def local(term):
    """Local name of an IRI, like rdf_split_url/3 in knowledge-test.pl."""
    return str(term).rsplit("#", 1)[-1]


class PMK:
    def __init__(self, owl_path=KNOW_OWL):
        self.path = Path(owl_path)
        self.g = rdflib.Graph()
        self.g.parse(str(self.path), format="xml")

    def _q(self, query, **bindings):
        return self.g.query(query, initNs=NAMESPACES, initBindings=bindings)

    # ------------------------------------------------------------------ lookup
    def resolve(self, name):
        """Find the individual whose local name is `name` (either namespace)."""
        for ns in (ONT, U50):
            iri = ns[name]
            if (iri, RDF.type, None) in self.g:
                return iri
        return None

    # ------------------------------------------------------- class hierarchy
    def find_subclass(self, cls):
        """pmk.pl: find_subclass(Class, SubClass) via rdfs_subclass_of/2."""
        rows = self._q(
            "SELECT DISTINCT ?s WHERE { ?s rdfs:subClassOf+ ?c . FILTER(isIRI(?s)) }",
            c=cls,
        )
        return sorted(local(r.s) for r in rows)

    def individuals_of(self, cls):
        """rdfs_individual_of(I, Class), as used in pmk.pl / knowledge-test.pl."""
        rows = self._q(
            "SELECT DISTINCT ?i WHERE { ?i rdf:type/rdfs:subClassOf* ?c }", c=cls
        )
        return sorted(local(r.i) for r in rows)

    def artifact_type(self, obj):
        """Asserted types of `obj` that are subclasses of artifactType
        (Can, Table, Box, Cup, Drawer, wineGlass in know.owl)."""
        rows = self._q(
            "SELECT DISTINCT ?t WHERE { ?o rdf:type ?t . "
            "?t rdfs:subClassOf+ ont:artifactType }",
            o=obj,
        )
        return sorted(local(r.t) for r in rows)

    # ------------------------------------------------------------ data values
    def find_dimension(self, obj):
        """pmk.pl: find_dimension(Artifact, Diameter, Height, Length).

        The Prolog predicate needs all of diameter, height and Length and fails
        otherwise. No individual in know.owl has all three, so every field is
        optional here; `width` is read as well.
        """
        rows = self._q(
            """SELECT ?d ?h ?l ?w WHERE {
                 OPTIONAL { ?o ont:diameter ?d }
                 OPTIONAL { ?o ont:height ?h }
                 OPTIONAL { ?o ont:Length ?l }
                 OPTIONAL { ?o ont:width ?w } }""",
            o=obj,
        )
        out = {}
        for r in rows:
            for key, val in (("diameter", r.d), ("height", r.h),
                             ("Length", r.l), ("width", r.w)):
                if val is not None:
                    out[key] = float(val)  # literal_type_conv/2 in pmk.pl
        return out

    # ------------------------------------------------------------ constraints
    def find_manip_const(self, obj):
        """knowledge-test.pl: find_manip_const(Obj, ManipConst).

        That predicate reads `has-manipConst` from an older ontology file. In
        know.owl the property is ont:hasManConstrains and its values are the
        individuals `fixed` and `freeManipulatable`. Returns None when nothing
        is asserted (the Prolog version returns `null`).
        """
        rows = list(self._q("SELECT ?c WHERE { ?o ont:hasManConstrains ?c }", o=obj))
        return local(rows[0].c) if rows else None

    def object_classification(self, obj):
        """knowledge-test.pl: object_classification(Obj, ObjType, Const),
        reduced to the manipulation constraint that know.owl provides."""
        const = self.find_manip_const(obj)
        if const is None:
            return "unknown", None
        if const == "freeManipulatable":
            return "freely-manipulatable", const
        return "constraint-oriented", const

    def find_action_const(self, obj):
        """Grasp constraints: u50:hasActionConstrains (AtBottom/AtMiddle/AtTop).

        No Prolog predicate in the repository reads this property; it is a plain
        rdf_has/3 lookup. In know.owl AtBottom/AtMiddle/AtTop are individuals of
        graspAtBottom/graspAtMiddle/graspAtTop and are also data properties, so
        an object can carry a number for the constraint (scheweppes AtMiddle 7.0).
        """
        rows = self._q(
            """SELECT ?c ?cls ?v WHERE {
                 ?o u50:hasActionConstrains ?c .
                 OPTIONAL { ?c rdf:type ?cls . ?cls rdfs:subClassOf u50:actionConstrains }
                 OPTIONAL { ?o ?c ?v . FILTER(isLiteral(?v)) } }""",
            o=obj,
        )
        return sorted(
            (local(r.c), local(r.cls) if r.cls else None,
             float(r.v) if r.v is not None else None)
            for r in rows
        )

    def find_color(self, obj):
        """knowledge-test.pl: find_color(Obj, Color) (reads `has-color` there).

        In know.owl a colour is stated with a data property that is a
        sub-property of ont:Color (ont:Color itself, u50:black, u50:white,
        u50:yellow, ...), e.g. smallTable02 black "black".
        """
        rows = self._q(
            "SELECT ?p ?v WHERE { ?o ?p ?v . ?p rdfs:subPropertyOf* ont:Color . "
            "FILTER(isLiteral(?v)) }",
            o=obj,
        )
        for r in rows:
            return str(r.v) or local(r.p)
        return None

    def placement_rooms(self, obj):
        """rdf_has(Obj, hasPlacementRoom, Room)."""
        rows = self._q("SELECT ?r WHERE { ?o u50:hasPlacementRoom ?r }", o=obj)
        return sorted(local(r.r) for r in rows)

    def can_not_place_on(self, obj):
        """rdf_has(Obj, canNotPlaceOn, Other)."""
        rows = self._q("SELECT ?r WHERE { ?o u50:canNotPlaceOn ?r }", o=obj)
        return sorted(local(r.r) for r in rows)

    # ---------------------------------------------------------------- sensing
    def sensors_for(self, obj):
        """Sensors whose ont:sense value is `obj`, with their range limits
        (u50:minDistance / u50:maxDistance)."""
        rows = self._q(
            """SELECT ?s ?lo ?hi WHERE {
                 ?s ont:sense ?o .
                 OPTIONAL { ?s u50:minDistance ?lo }
                 OPTIONAL { ?s u50:maxDistance ?hi } }""",
            o=obj,
        )
        return sorted(
            (local(r.s), float(r.lo) if r.lo is not None else None,
             float(r.hi) if r.hi is not None else None)
            for r in rows
        )

    # ------------------------------------------------------------------ robot
    def robot_parts(self, robot):
        """rdf_has(Robot, hasPart, Part) with the asserted class of each part.
        For `tiago`: arm (Arm), gripper (TwoFinger), mobileBase (mobileBase)."""
        rows = self._q(
            """SELECT ?p ?t WHERE {
                 ?r ont:hasPart ?p .
                 OPTIONAL { ?p rdf:type ?t . ?t rdfs:subClassOf+ ont:ActorClass } }""",
            r=robot,
        )
        return sorted((local(r.p), local(r.t) if r.t else None) for r in rows)

    def sensor_devices(self, robot):
        """rdf_has(Robot, hasSensorDevice, Sensor) with what each sensor senses
        (ont:sense) and its range limits (u50:minDistance / u50:maxDistance).
        For `tiago`: RFID and tiagoCam."""
        rows = self._q(
            """SELECT ?s ?what ?lo ?hi WHERE {
                 ?r ont:hasSensorDevice ?s .
                 OPTIONAL { ?s ont:sense ?what }
                 OPTIONAL { ?s u50:minDistance ?lo }
                 OPTIONAL { ?s u50:maxDistance ?hi } }""",
            r=robot,
        )
        return sorted(
            (local(r.s), local(r.what) if r.what else None,
             float(r.lo) if r.lo is not None else None,
             float(r.hi) if r.hi is not None else None)
            for r in rows
        )

    def sensed_by(self, obj):
        """rdf_has(Obj, isSensedBy, Sensor)."""
        rows = self._q("SELECT ?s WHERE { ?o u50:isSensedBy ?s }", o=obj)
        return sorted(local(r.s) for r in rows)


# ------------------------------------------------------------ spatial relation
def on(top_pos, top_dims, bottom_pos, bottom_dims, tol=0.05, gap=0.005):
    """Qualitative `on` computed from poses, after prolog/p.pl.

    p.pl: `on` requires the bottom object to be lower (BZ < TZ);
    in_ContGeneric_at_time/3 compares axis-aligned extents with a 0.05
    tolerance and ignores orientation. Here the x/y test of in_ContGeneric is
    combined with the z test of `on`, plus a check that the two surfaces meet
    within `gap` metres. Positions are bounding-box centres, dims are (x, y, z).
    """
    tx, ty, tz = top_pos
    bx, by, bz = bottom_pos
    td, tw, th = top_dims
    bd, bw, bh = bottom_dims
    inside_xy = (
        tx - 0.5 * td >= bx - 0.5 * bd - tol and tx + 0.5 * td <= bx + 0.5 * bd + tol
        and ty - 0.5 * tw >= by - 0.5 * bw - tol and ty + 0.5 * tw <= by + 0.5 * bw + tol
    )
    above = bz < tz
    touching = abs((tz - 0.5 * th) - (bz + 0.5 * bh)) <= gap
    return bool(inside_xy and above and touching)
