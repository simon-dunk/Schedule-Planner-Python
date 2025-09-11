#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations
import http.server
import socketserver
import os
import json
from urllib.parse import parse_qs

# ================================
# In-Memory Graduation KB Engine
# (Fully Integrated)
# ================================
from dataclasses import dataclass, field
from typing import List, Dict, Set, Callable, Optional, Tuple, Iterable, Any, Union
from itertools import product, combinations
import heapq

PLANNER = "/planner"
KB = "/kb"

# ---------- Domain Model ----------

@dataclass(frozen=True)
class Course:
    code: str                     # e.g., "CS 101"
    title: str
    credits: int
    area: str = ""                # e.g., "CS", "MATH", "GENED:NATSCI"
    level: int = 100              # 100, 200, 300, 400...
    tags: Set[str] = field(default_factory=set)  # e.g., {"lab", "writing", "capstone"}

    def to_dict(self) -> Dict[str, Any]:
        return {
            "code": self.code,
            "title": self.title,
            "credits": self.credits,
            "area": self.area,
            "level": self.level,
            "tags": sorted(list(self.tags)),
        }

@dataclass
class CompletedCourse:
    code: str
    grade: float                  # 0.0 - 4.0 scale
    term: str = ""                # optional (e.g., "Fall 2024")

    def to_dict(self) -> Dict[str, Any]:
        return {"code": self.code, "grade": self.grade, "term": self.term}

@dataclass
class Student:
    id: str
    name: str
    transcript: List[CompletedCourse]
    program_name: str = ""
    overrides: Dict[str, Any] = field(default_factory=dict)

    def completed_set(self, min_grade: float = 0.0) -> Set[str]:
        return {c.code for c in self.transcript if c.grade >= min_grade}

    def gpa(self) -> float:
        if not self.transcript:
            return 0.0
        total_points = sum(c.grade for c in self.transcript)
        return total_points / len(self.transcript)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "program_name": self.program_name,
            "transcript": [c.to_dict() for c in self.transcript],
            "overrides": self.overrides,
        }

# ---------- Prerequisite Expressions (AND/OR) ----------

class PrereqExpr:
    def is_satisfied(self, completed: Set[str]) -> bool:
        raise NotImplementedError
    def minimal_option_sets(self, completed: Set[str]) -> List[Set[str]]:
        raise NotImplementedError
    def __and__(self, other: "PrereqExpr") -> "PrereqExpr":
        return AndExpr(self, other)
    def __or__(self, other: "PrereqExpr") -> "PrereqExpr":
        return OrExpr(self, other)

class CourseExpr(PrereqExpr):
    def __init__(self, code: str):
        self.code = code
    def is_satisfied(self, completed: Set[str]) -> bool:
        return self.code in completed
    def minimal_option_sets(self, completed: Set[str]) -> List[Set[str]]:
        return [set()] if self.code in completed else [{self.code}]
    def to_json(self) -> Dict[str, Any]:
        return {"course": self.code}
    def __repr__(self): return f"Course({self.code})"

class AndExpr(PrereqExpr):
    def __init__(self, left: PrereqExpr, right: PrereqExpr):
        self.left = left; self.right = right
    def is_satisfied(self, completed: Set[str]) -> bool:
        return self.left.is_satisfied(completed) and self.right.is_satisfied(completed)
    def minimal_option_sets(self, completed: Set[str]) -> List[Set[str]]:
        left_sets = self.left.minimal_option_sets(completed)
        right_sets = self.right.minimal_option_sets(completed)
        combos = [set(L) | set(R) for L, R in product(left_sets, right_sets)]
        unique, seen = [], set()
        for s in combos:
            key = tuple(sorted(s))
            if key not in seen:
                seen.add(key); unique.append(s)
        return unique
    def to_json(self) -> Dict[str, Any]:
        return {"op": "AND", "items": [expr_to_json(self.left), expr_to_json(self.right)]}
    def __repr__(self): return f"({self.left} AND {self.right})"

class OrExpr(PrereqExpr):
    def __init__(self, left: PrereqExpr, right: PrereqExpr):
        self.left = left; self.right = right
    def is_satisfied(self, completed: Set[str]) -> bool:
        return self.left.is_satisfied(completed) or self.right.is_satisfied(completed)
    def minimal_option_sets(self, completed: Set[str]) -> List[Set[str]]:
        options = self.left.minimal_option_sets(completed) + self.right.minimal_option_sets(completed)
        unique, seen = [], set()
        for s in options:
            key = tuple(sorted(s))
            if key not in seen:
                seen.add(key); unique.append(s)
        return unique
    def to_json(self) -> Dict[str, Any]:
        return {"op": "OR", "items": [expr_to_json(self.left), expr_to_json(self.right)]}
    def __repr__(self): return f"({self.left} OR {self.right})"

def course(code: str) -> PrereqExpr:
    return CourseExpr(code)

def all_of(*codes_or_exprs: Union[str, PrereqExpr]) -> PrereqExpr:
    expr: PrereqExpr = course(codes_or_exprs[0]) if isinstance(codes_or_exprs[0], str) else codes_or_exprs[0]
    for x in codes_or_exprs[1:]:
        e = course(x) if isinstance(x, str) else x
        expr = expr & e
    return expr

def any_of(*codes_or_exprs: Union[str, PrereqExpr]) -> PrereqExpr:
    expr: PrereqExpr = course(codes_or_exprs[0]) if isinstance(codes_or_exprs[0], str) else codes_or_exprs[0]
    for x in codes_or_exprs[1:]:
        e = course(x) if isinstance(x, str) else x
        expr = expr | e
    return expr

def parse_prereq_expr(obj: Dict[str, Any]) -> PrereqExpr:
    if not isinstance(obj, dict):
        raise ValueError("Prereq expression must be an object")
    if "course" in obj:
        return course(obj["course"])
    op = obj.get("op")
    items = obj.get("items", [])
    if op not in ("AND", "OR") or not isinstance(items, list) or len(items) < 2:
        raise ValueError("Invalid prereq expression: need 'op' AND/OR and at least two items")
    exprs = [parse_prereq_expr(x) for x in items]
    acc = exprs[0]
    for e in exprs[1:]:
        acc = AndExpr(acc, e) if op == "AND" else OrExpr(acc, e)
    return acc

def expr_to_json(expr: PrereqExpr) -> Dict[str, Any]:
    if hasattr(expr, "to_json"):
        return expr.to_json()  # type: ignore
    return {"expr": str(expr)}

@dataclass
class Catalog:
    courses: Dict[str, Course] = field(default_factory=dict)
    prereqs: Dict[str, PrereqExpr] = field(default_factory=dict)  # course_code -> expr

    def add_course(self, c: Course):
        self.courses[c.code] = c
    def set_prerequisite(self, course_code: str, expr: PrereqExpr):
        self.prereqs[course_code] = expr
    def get_prereq_expr(self, course_code: str) -> Optional[PrereqExpr]:
        return self.prereqs.get(course_code)
    def to_dict(self) -> Dict[str, Any]:
        return {
            "courses": [c.to_dict() for c in sorted(self.courses.values(), key=lambda x: x.code)],
            "prereqs": {code: expr_to_json(expr) for code, expr in self.prereqs.items()},
        }

# ---------- Requirements ----------

@dataclass
class MissingItem:
    kind: str
    code: str = ""
    details: str = ""
    meta: Dict[str, Any] = field(default_factory=dict)
    def to_dict(self) -> Dict[str, Any]:
        return {"kind": self.kind, "code": self.code, "details": self.details, "meta": self.meta}

@dataclass
class RequirementResult:
    name: str
    satisfied: bool
    missing: List[MissingItem] = field(default_factory=list)
    summary: str = ""
    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "satisfied": self.satisfied,
            "summary": self.summary,
            "missing": [m.to_dict() for m in self.missing],
        }

class Requirement:
    name: str = "Requirement"
    def evaluate(self, student: Student, catalog: Catalog) -> RequirementResult:
        raise NotImplementedError
    def to_export(self) -> Dict[str, Any]:
        return {"type": "unknown", "name": getattr(self, "name", "Requirement")}

class CoursesRequirement(Requirement):
    def __init__(self, name: str, required_courses: Iterable[str], min_grade: float = 0.0, enforce_prereqs: bool = True):
        self.name = name
        self.required = set(required_courses)
        self.min_grade = min_grade
        self.enforce_prereqs = enforce_prereqs
    def evaluate(self, student: Student, catalog: Catalog) -> RequirementResult:
        completed = {c.code for c in student.transcript if c.grade >= self.min_grade}
        missing_items: List[MissingItem] = []
        to_take = sorted(self.required - completed)
        for code in to_take:
            mi = MissingItem(kind="course", code=code, details=f"Take {code}")
            if self.enforce_prereqs:
                expr = catalog.get_prereq_expr(code)
                if expr and not expr.is_satisfied(completed):
                    opts = expr.minimal_option_sets(completed)
                    opts = [sorted(list(o)) for o in opts if len(o) > 0]
                    if opts:
                        mi.meta["prereq_options"] = opts
                        mi.details += f" (prereqs needed: choose one option from {opts})"
            missing_items.append(mi)
        satisfied = len(to_take) == 0
        summary = "All required courses completed." if satisfied else f"Missing {len(to_take)} course(s)."
        return RequirementResult(self.name, satisfied, missing_items, summary)
    def to_export(self) -> Dict[str, Any]:
        return {
            "type": "courses",
            "name": self.name,
            "required_courses": sorted(list(self.required)),
            "min_grade": self.min_grade,
            "enforce_prereqs": self.enforce_prereqs,
        }

class GPARequirement(Requirement):
    def __init__(self, name: str, threshold: float, in_area: Optional[str] = None):
        self.name = name; self.threshold = threshold; self.in_area = in_area
    def evaluate(self, student: Student, catalog: Catalog) -> RequirementResult:
        if self.in_area is None:
            gpa = student.gpa()
            ok = gpa >= self.threshold
            missing = [] if ok else [MissingItem(kind="gpa", details=f"Overall GPA {gpa:.2f} < {self.threshold:.2f}")]
            return RequirementResult(self.name, ok, missing, f"Overall GPA {gpa:.2f}")
        grades = []
        for cc in student.transcript:
            course_obj = catalog.courses.get(cc.code)
            if course_obj and (course_obj.area == self.in_area or self.in_area in course_obj.area.split(":")):
                grades.append(cc.grade)
        gpa = sum(grades)/len(grades) if grades else 0.0
        ok = (len(grades) > 0) and gpa >= self.threshold
        missing = [] if ok else [MissingItem(kind="gpa", details=f"{self.in_area} GPA {gpa:.2f} < {self.threshold:.2f}")]
        return RequirementResult(self.name, ok, missing, f"{self.in_area} GPA {gpa:.2f}")
    def to_export(self) -> Dict[str, Any]:
        return {"type": "gpa", "name": self.name, "threshold": self.threshold, "in_area": self.in_area}

class CreditsRequirement(Requirement):
    def __init__(self, name: str, min_credits: int, area: Optional[str] = None, level_at_least: Optional[int] = None, tags_any: Optional[Set[str]] = None):
        self.name = name
        self.min_credits = min_credits
        self.area = area
        self.level_at_least = level_at_least
        self.tags_any = tags_any or set()
    def evaluate(self, student: Student, catalog: Catalog) -> RequirementResult:
        earned = 0
        for cc in student.transcript:
            course_obj = catalog.courses.get(cc.code)
            if not course_obj:
                continue
            if self.area and not (course_obj.area == self.area or self.area in course_obj.area.split(":")):
                continue
            if self.level_at_least and not (course_obj.level >= self.level_at_least):
                continue
            if self.tags_any and not (self.tags_any & course_obj.tags):
                continue
            earned += course_obj.credits
        ok = earned >= self.min_credits
        missing = []
        if not ok:
            missing.append(MissingItem(
                kind="credits",
                details=f"Need {self.min_credits - earned} more credit(s) in area={self.area or 'ANY'}"
                        f"{' at level ≥ ' + str(self.level_at_least) if self.level_at_least else ''}"
                        f"{' with tags ' + ','.join(sorted(self.tags_any)) if self.tags_any else ''}",
                meta={"credits_needed": self.min_credits - earned}
            ))
        return RequirementResult(self.name, ok, missing, f"{earned}/{self.min_credits} credits satisfied")
    def to_export(self) -> Dict[str, Any]:
        return {
            "type": "credits",
            "name": self.name,
            "min_credits": self.min_credits,
            "area": self.area,
            "level_at_least": self.level_at_least,
            "tags_any": sorted(list(self.tags_any)),
        }

class CompositeRequirement(Requirement):
    def __init__(self, name: str, subs: List[Requirement], mode: str = "ALL", k: int = 0):
        self.name = name; self.subs = subs; self.mode = mode; self.k = k
    def evaluate(self, student: Student, catalog: Catalog) -> RequirementResult:
        results = [sub.evaluate(student, catalog) for sub in self.subs]
        satisfied_count = sum(r.satisfied for r in results)
        missing_items = [mi for r in results for mi in r.missing]
        if self.mode == "ALL":
            ok = all(r.satisfied for r in results); summary = f"{satisfied_count}/{len(results)} subrequirements satisfied"
        elif self.mode == "ANY":
            ok = any(r.satisfied for r in results); summary = f"{satisfied_count}/≥1 subrequirements satisfied"
        elif self.mode == "K_OF_N":
            ok = satisfied_count >= self.k; summary = f"{satisfied_count}/{self.k} required subrequirements satisfied"
        else:
            raise ValueError("Unknown mode")
        return RequirementResult(self.name, ok, [] if ok else missing_items, summary)
    def to_export(self) -> Dict[str, Any]:
        return {
            "type": "composite",
            "name": self.name,
            "mode": self.mode,
            "k": self.k,
            "subs": [s.to_export() for s in self.subs],
        }

class FunctionRequirement(Requirement):
    def __init__(self, name: str, func: Callable[[Student, Catalog], RequirementResult]):
        self.name = name; self.func = func
    def evaluate(self, student: Student, catalog: Catalog) -> RequirementResult:
        res = self.func(student, catalog); res.name = self.name; return res
    def to_export(self) -> Dict[str, Any]:
        return {"type": "function", "name": self.name}

# ---------- Program / Engine ----------

@dataclass
class Program:
    name: str
    requirements: List[Requirement] = field(default_factory=list)
    def add_requirement(self, req: Requirement):
        self.requirements.append(req)
    def add_rule_on_the_fly(self, name: str, func: Callable[[Student, Catalog], RequirementResult]):
        self.requirements.append(FunctionRequirement(name, func))
    def to_dict(self) -> Dict[str, Any]:
        return {"name": self.name, "requirements": [r.to_export() for r in self.requirements]}

@dataclass
class GraduationReport:
    program: str
    can_graduate: bool
    results: List[RequirementResult]
    missing_all: List[MissingItem]
    def to_dict(self) -> Dict[str, Any]:
        return {
            "program": self.program,
            "can_graduate": self.can_graduate,
            "results": [r.to_dict() for r in self.results],
            "missing_all": [m.to_dict() for m in self.missing_all],
        }
    def to_text(self) -> str:
        lines = [f"Program: {self.program}", f"Eligible to Graduate: {'YES' if self.can_graduate else 'NO'}", ""]
        for r in self.results:
            status = "OK" if r.satisfied else "MISSING"
            lines.append(f"[{status}] {r.name}: {r.summary}")
            for mi in r.missing:
                lines.append(f"  - ({mi.kind}) {mi.details}")
        return "\n".join(lines)

def evaluate_graduation(student: Student, program: Program, catalog: Catalog) -> GraduationReport:
    results: List[RequirementResult] = [req.evaluate(student, catalog) for req in program.requirements]
    can_grad = all(r.satisfied for r in results)
    missing_all = [mi for r in results for mi in r.missing]
    return GraduationReport(program.name, can_grad, results, missing_all)

# ---------- Safe Rule Factory ----------

def requirement_from_json(defn: Dict[str, Any]) -> Requirement:
    rtype = defn.get("type")
    name = defn.get("name", rtype or "Requirement")
    if rtype == "courses":
        return CoursesRequirement(
            name=name,
            required_courses=defn.get("required_courses", []),
            min_grade=float(defn.get("min_grade", 0.0)),
            enforce_prereqs=bool(defn.get("enforce_prereqs", True)),
        )
    elif rtype == "gpa":
        return GPARequirement(
            name=name,
            threshold=float(defn.get("threshold", 0.0)),
            in_area=defn.get("in_area"),
        )
    elif rtype == "credits":
        tags = set(defn.get("tags_any", []))
        return CreditsRequirement(
            name=name,
            min_credits=int(defn.get("min_credits", 0)),
            area=defn.get("area"),
            level_at_least=int(defn["level_at_least"]) if defn.get("level_at_least") is not None else None,
            tags_any=tags if tags else set(),
        )
    elif rtype == "composite":
        subs_defs = defn.get("subs", [])
        subs = [requirement_from_json(sd) for sd in subs_defs]
        return CompositeRequirement(
            name=name,
            subs=subs,
            mode=defn.get("mode", "ALL"),
            k=int(defn.get("k", 0)),
        )
    else:
        raise ValueError(f"Unsupported rule type: {rtype}")

# ---------- Seeding ----------

def seed_example(catalog: Catalog, program: Program):
    for c in [
        Course("CS 101", "Intro to CS", 3, area="CS", level=100),
        Course("CS 201", "Data Structures", 3, area="CS", level=200),
        Course("CS 301", "Algorithms", 3, area="CS", level=300),
        Course("CS 495", "Capstone Project", 3, area="CS", level=400, tags={"capstone"}),
        Course("MATH 101", "Calculus I", 4, area="MATH", level=100),
        Course("MATH 115", "Applied Calculus", 4, area="MATH", level=100),
        Course("ENG 101", "Composition", 3, area="GENED:WRIT", level=100, tags={"writing"}),
        Course("PHYS 101", "Physics I", 4, area="GENED:NATSCI", level=100, tags={"lab"}),
        Course("HIST 201", "World History", 3, area="GENED:SS", level=200),
    ]:
        catalog.add_course(c)
    catalog.set_prerequisite("CS 201", all_of("CS 101", any_of("MATH 101", "MATH 115")))
    catalog.set_prerequisite("CS 301", course("CS 201"))
    catalog.set_prerequisite("CS 495", course("CS 301"))
    program.add_requirement(CoursesRequirement("Core CS Courses", ["CS 101", "CS 201", "CS 301"]))
    program.add_requirement(CoursesRequirement("Capstone", ["CS 495"]))
    program.add_requirement(CreditsRequirement("Upper-division CS credits (≥300)", 6, area="CS", level_at_least=300))
    program.add_requirement(GPARequirement("Overall GPA ≥ 2.0", 2.0))
    program.add_requirement(CreditsRequirement("General Education (Any) credits", 30))

# ---------- Planner Helpers ----------

def _credits_for(code: str, catalog: Catalog) -> int:
    co = catalog.courses.get(code)
    return co.credits if co else 0

def _title_for(code: str, catalog: Catalog) -> str:
    co = catalog.courses.get(code)
    return co.title if co else code

def expand_prereqs_transitively(
    target_course: str,
    completed: Set[str],
    catalog: Catalog,
    max_branch: int = 4,
    max_depth: int = 6,
    _depth: int = 0,
    _visited: Optional[Set[str]] = None
) -> List[Set[str]]:
    if _visited is None:
        _visited = set()
    if _depth > max_depth or target_course in _visited:
        return [set()]
    _visited = set(_visited); _visited.add(target_course)
    expr = catalog.get_prereq_expr(target_course)
    if not expr:
        return [set()]
    if expr.is_satisfied(completed):
        return [set()]
    base_options = expr.minimal_option_sets(completed)
    base_options = sorted(base_options, key=lambda s: (len(s), sum(_credits_for(x, catalog) for x in s)))[:max_branch]
    out: List[Set[str]] = []
    for opt in base_options:
        opt = set(opt)
        combos = [set()]
        for p in sorted(opt):
            if p in completed: continue
            sub_needed_list = expand_prereqs_transitively(
                p, completed | opt, catalog, max_branch, max_depth, _depth + 1, _visited
            )
            new_combos = []
            for base in combos:
                for sub in sub_needed_list:
                    new_combos.append(set(base) | set(sub))
            combos = new_combos
        for c in combos:
            out.append(set(opt) | set(c))
    unique = []
    seen = set()
    for s in out:
        key = tuple(sorted(s))
        if key not in seen:
            seen.add(key); unique.append(s)
    return unique or [set()]

def candidate_courses_for_credits_req(
    req: CreditsRequirement, student: Student, catalog: Catalog, exclude: Set[str]
) -> List[Course]:
    completed = student.completed_set()
    candidates = []
    for c in catalog.courses.values():
        if c.code in completed or c.code in exclude: continue
        if req.area and not (c.area == req.area or req.area in c.area.split(":")): continue
        if req.level_at_least and not (c.level >= req.level_at_least): continue
        if req.tags_any and not (req.tags_any & c.tags): continue
        candidates.append(c)
    candidates.sort(key=lambda c: (-c.credits, -c.level, c.code))
    return candidates

def build_credit_fill_options(
    req: CreditsRequirement,
    need_credits: int,
    student: Student,
    catalog: Catalog,
    base_plan: Set[str],
    max_variants: int = 3
) -> List[Set[str]]:
    exclude = set(base_plan)
    variants: List[Set[str]] = []
    base_candidates = candidate_courses_for_credits_req(req, student, catalog, exclude)
    def greedy_fill(cands: List[Course]) -> Set[str]:
        picked = set(); credits = 0
        for co in cands:
            if credits >= need_credits: break
            picked.add(co.code); credits += co.credits
        return picked
    if base_candidates:
        variants.append(greedy_fill(base_candidates))
    if len(base_candidates) > 1:
        variants.append(greedy_fill(base_candidates[1:]))
    if len(base_candidates) > 2:
        variants.append(greedy_fill(base_candidates[2:]))
    out = []; seen = set()
    for v in variants[:max_variants]:
        v = {x for x in v if x not in exclude}
        key = tuple(sorted(v))
        if v and key not in seen:
            seen.add(key); out.append(v)
    return out

def generate_graduation_plans(
    student: Student,
    program: Program,
    catalog: Catalog,
    max_plans: int = 8,
    max_options_per_course: int = 3,
    max_branch: int = 4,
    include_elective_prereqs: bool = True
) -> Dict[str, Any]:
    base_eval = [req.evaluate(student, catalog) for req in program.requirements]
    completed = student.completed_set()
    missing_course_by_req: Dict[str, List[str]] = {}
    missing_credit_reqs: List[Tuple[CreditsRequirement, int]] = []
    missing_gpa: List[RequirementResult] = []
    for req in program.requirements:
        res = req.evaluate(student, catalog)
        if isinstance(req, CoursesRequirement):
            codes = [mi.code for mi in res.missing if mi.kind == "course" and mi.code]
            if codes: missing_course_by_req[req.name] = codes
        elif isinstance(req, CreditsRequirement):
            for mi in res.missing:
                if mi.kind == "credits":
                    need = int(mi.meta.get("credits_needed", 0))
                    if need > 0: missing_credit_reqs.append((req, need))
        elif isinstance(req, GPARequirement):
            if not res.satisfied:
                missing_gpa.append(res)
    per_course_options: List[List[Tuple[str, Set[str]]]] = []
    for req_name, codes in missing_course_by_req.items():
        for code in codes:
            opts = expand_prereqs_transitively(code, completed, catalog, max_branch=max_branch)
            def score(s: Set[str]) -> Tuple[int, int]:
                return (len(s), sum(_credits_for(x, catalog) for x in s))
            opts = sorted(opts, key=score)[:max_options_per_course]
            if not opts: opts = [set()]
            per_course_options.append([(code, o) for o in opts])
    initial_plan_sets: List[Set[str]] = []
    initial_reasons: List[Dict[str, List[str]]] = []
    if per_course_options:
        for combo in product(*per_course_options):
            plan_courses = set(); reasons: Dict[str, List[str]] = {}
            for (core_code, prereq_set) in combo:
                plan_courses.add(core_code)
                reasons.setdefault(core_code, []).append("core requirement")
                for p in prereq_set:
                    plan_courses.add(p)
                    reasons.setdefault(p, []).append(f"prereq for {core_code}")
            initial_plan_sets.append(plan_courses)
            initial_reasons.append(reasons)
    else:
        initial_plan_sets = [set()]
        initial_reasons = [{}]
    final_plans: List[Tuple[Set[str], Dict[str, List[str]]]] = []
    for base_set, base_reasons in zip(initial_plan_sets, initial_reasons):
        variant_sets = [(set(base_set), dict((k, list(v)) for k, v in base_reasons.items()))]
        for (creq, need_credits) in missing_credit_reqs:
            new_variants: List[Tuple[Set[str], Dict[str, List[str]]]] = []
            options = build_credit_fill_options(creq, need_credits, student, catalog, base_set, max_variants=3)
            if not options:
                new_variants.extend(variant_sets)
            else:
                for vset, vreasons in variant_sets:
                    for opt in options:
                        v2 = set(vset)
                        r2 = dict((k, list(v)) for k, v in vreasons.items())
                        for e in opt:
                            v2.add(e)
                            r2.setdefault(e, []).append(f"elective for '{creq.name}'")
                            if include_elective_prereqs:
                                needp_opts = expand_prereqs_transitively(e, completed | v2, catalog, max_branch=max_branch)
                                if needp_opts:
                                    smallest = min(needp_opts, key=lambda s: (len(s), sum(_credits_for(x, catalog) for x in s)))
                                    for p in smallest:
                                        if p not in completed and p not in v2:
                                            v2.add(p)
                                            r2.setdefault(p, []).append(f"prereq for {e}")
                        new_variants.append((v2, r2))
            variant_sets = new_variants
        final_plans.extend(variant_sets)
    scored: List[Tuple[Tuple[int, int, int], Tuple[Set[str], Dict[str, List[str]]]]] = []
    for (pc, reasons) in final_plans:
        total_credits = sum(_credits_for(x, catalog) for x in pc)
        score = (len(pc), total_credits, sum(1 for _ in pc if _credits_for(_, catalog) == 0))
        scored.append((score, (pc, reasons)))
    uniq = {}
    for sc, pr in scored:
        key = tuple(sorted(pr[0]))
        if key not in uniq or sc < uniq[key][0]:
            uniq[key] = (sc, pr)
    top = heapq.nsmallest(max_plans, uniq.values(), key=lambda x: x[0])
    plans_out = []
    for _, (plan_set, reasons) in top:
        aug_transcript = list(student.transcript)
        for code in sorted(plan_set):
            if code not in completed:
                aug_transcript.append(CompletedCourse(code=code, grade=3.0, term="(planned)"))
        aug_student = Student(id=student.id, name=student.name, program_name=student.program_name, transcript=aug_transcript)
        report = evaluate_graduation(aug_student, program, catalog)
        detailed_courses = []
        for code in sorted(plan_set, key=lambda x: (catalog.courses.get(x).level if catalog.courses.get(x) else 0, x)):
            detailed_courses.append({
                "code": code,
                "title": _title_for(code, catalog),
                "credits": _credits_for(code, catalog),
                "reasons": sorted(set(reasons.get(code, [])))
            })
        plans_out.append({
            "courses": detailed_courses,
            "total_credits": sum(c["credits"] for c in detailed_courses),
            "can_graduate": report.can_graduate,
            "still_missing": [m.to_dict() for m in report.missing_all],
        })
    notes = []
    if missing_gpa:
        notes.append("GPA requirement(s) currently unmet. Course selection alone may not suffice; policies vary.")
    if not plans_out:
        notes.append("No feasible plans found under current limits. Try increasing max_plans or adjusting catalog/rules.")
    return {"plans": plans_out, "notes": notes}

# ================================
# Server: routes + static delivery
# ================================

# ---- In-memory state ----
CATALOG = Catalog()
PROGRAMS: Dict[str, Program] = {}

def ensure_seeded():
    if not PROGRAMS:
        default_prog = Program("B.S. in Computer Science")
        seed_example(CATALOG, default_prog)
        PROGRAMS[default_prog.name] = default_prog

# ---- Helpers ----
def read_body_json(handler) -> dict:
    length = int(handler.headers.get('Content-Length', 0))
    raw = handler.rfile.read(length) if length > 0 else b''
    if not raw:
        return {}
    try:
        return json.loads(raw.decode('utf-8'))
    except json.JSONDecodeError:
        return {}

def send_json(handler, obj, status=200):
    data = json.dumps(obj, indent=2).encode('utf-8')
    handler.send_response(status)
    handler.send_header('Content-Type', 'application/json; charset=utf-8')
    handler.send_header('Content-Length', str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)

def serve_text_file(handler, filename, content_type):
    try:
        with open(filename, 'r', encoding='utf-8') as f:
            content = f.read().encode('utf-8')
        handler.send_response(200)
        handler.send_header('Content-type', content_type)
        handler.send_header('Content-Length', str(len(content)))
        handler.end_headers()
        handler.wfile.write(content)
    except FileNotFoundError:
        handler.send_error(404, f"File {filename} not found")

class ScheduleHandler(http.server.SimpleHTTPRequestHandler):

    def do_GET(self):
        ensure_seeded()
        # ---- Preserve existing routes ----
        if self.path == '/' or self.path == '/index.html':
            self.serve_file('index.html', 'text/html')
        elif self.path == '/styles.css':
            self.serve_file('styles.css', 'text/css')
        elif self.path == '/script.js':
            self.serve_file('script.js', 'application/javascript')

        # ---- New KB UI routes ----
        elif self.path == '/kb.html':
            self.serve_file('kb.html', 'text/html')
        elif self.path == '/kb.js':
            self.serve_file('kb.js', 'application/javascript')

        # ---- Planner UI routes ----
        elif self.path == '/planner.html':
            self.serve_file('planner.html', 'text/html')
        elif self.path == '/planner.js':
            self.serve_file('planner.js', 'application/javascript')

        # ---- API: state ----
        elif self.path == '/api/kb/state':
            prog = next(iter(PROGRAMS.values()))
            send_json(self, {
                "catalog": CATALOG.to_dict(),
                "program": prog.to_dict(),
                "programs": [p.to_dict() for p in PROGRAMS.values()]
            })
        else:
            self.send_error(404)

    def serve_file(self, filename, content_type):
        serve_text_file(self, filename, content_type)

    def do_POST(self):
        ensure_seeded()
        if self.path == '/api/kb/add_course':
            payload = read_body_json(self)
            try:
                c = Course(
                    code=payload["code"],
                    title=payload.get("title", payload["code"]),
                    credits=int(payload.get("credits", 0)),
                    area=payload.get("area", ""),
                    level=int(payload.get("level", 100)),
                    tags=set(payload.get("tags", []))
                )
                CATALOG.add_course(c)
                send_json(self, {"ok": True, "course": c.to_dict()})
            except Exception as e:
                send_json(self, {"ok": False, "error": str(e)}, status=400)

        elif self.path == '/api/kb/set_prereq':
            payload = read_body_json(self)
            try:
                course_code = payload["course_code"]
                expr_json = payload["expr"]
                expr = parse_prereq_expr(expr_json)
                CATALOG.set_prerequisite(course_code, expr)
                send_json(self, {"ok": True, "course_code": course_code, "expr": expr_json})
            except Exception as e:
                send_json(self, {"ok": False, "error": str(e)}, status=400)

        elif self.path == '/api/kb/add_rule':
            payload = read_body_json(self)
            try:
                program_name = payload.get("program", None) or next(iter(PROGRAMS))
                prog = PROGRAMS[program_name]
                rule_def = payload["rule"]
                req = requirement_from_json(rule_def)
                prog.add_requirement(req)
                send_json(self, {"ok": True, "program": prog.to_dict()})
            except Exception as e:
                send_json(self, {"ok": False, "error": str(e)}, status=400)

        elif self.path == '/api/kb/report':
            payload = read_body_json(self)
            try:
                sdata = payload["student"]
                transcript = [
                    CompletedCourse(code=cc["code"], grade=float(cc.get("grade", 0.0)), term=cc.get("term", ""))
                    for cc in sdata.get("transcript", [])
                ]
                student = Student(
                    id=sdata.get("id", "N/A"),
                    name=sdata.get("name", "Student"),
                    program_name=sdata.get("program_name", next(iter(PROGRAMS))),
                    transcript=transcript
                )
                prog_name = payload.get("program") or student.program_name
                program = PROGRAMS.get(prog_name)
                if not program:
                    raise ValueError(f"Program '{prog_name}' not found")
                report = evaluate_graduation(student, program, CATALOG)
                send_json(self, {"ok": True, "report": report.to_dict(), "text": report.to_text()})
            except Exception as e:
                send_json(self, {"ok": False, "error": str(e)}, status=400)

        elif self.path == '/api/kb/plans':
            payload = read_body_json(self)
            try:
                sdata = payload["student"]
                transcript = [
                    CompletedCourse(code=cc["code"], grade=float(cc.get("grade", 0.0)), term=cc.get("term", ""))
                    for cc in sdata.get("transcript", [])
                ]
                student = Student(
                    id=sdata.get("id", "N/A"),
                    name=sdata.get("name", "Student"),
                    program_name=sdata.get("program_name", next(iter(PROGRAMS))),
                    transcript=transcript
                )
                prog_name = payload.get("program") or student.program_name
                program = PROGRAMS.get(prog_name)
                if not program:
                    raise ValueError(f"Program '{prog_name}' not found")

                max_plans = int(payload.get("max_plans", 8))
                max_options_per_course = int(payload.get("max_options_per_course", 3))
                include_elective_prereqs = bool(payload.get("include_elective_prereqs", True))

                result = generate_graduation_plans(
                    student, program, CATALOG,
                    max_plans=max_plans,
                    max_options_per_course=max_options_per_course,
                    include_elective_prereqs=include_elective_prereqs
                )
                send_json(self, {"ok": True, **result})
            except Exception as e:
                send_json(self, {"ok": False, "error": str(e)}, status=400)

        else:
            self.send_error(404)

def run_server(port=8000):
    with socketserver.TCPServer(("", port), ScheduleHandler) as httpd:
        print(f"Schedule Manager running at http://localhost:{port}")
        print("Press Ctrl+C to stop the server")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nServer stopped.")

if __name__ == "__main__":
    import sys
    port = 8000
    if len(sys.argv) > 1:
        try:
            port = int(sys.argv[1])
        except ValueError:
            print("Invalid port number. Using default port 8000.")
    run_server(port)
