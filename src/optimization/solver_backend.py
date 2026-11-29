"""PuLP 4.3.1 solver detection, SciPy HiGHS MIP bridge, and solver status reporting."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pulp
from pulp import constants as pulp_const
from pulp.apis.core import LpSolver, LpSolver_API
import scipy
import scipy.optimize as scipy_opt


class SolverUnavailableError(RuntimeError):
    """Raised when no verified mixed-integer optimization solver is available."""


@dataclass(frozen=True)
class SolverInfo:
    """Metadata describing an inspected or active MIP optimization backend."""

    key: str
    display_name: str
    version: str
    available: bool
    is_preferred_cbc: bool
    detail: str


def _detect_pulp_solver(solver_name: str) -> tuple[bool, Any]:
    """Safely check whether a built-in PuLP solver is usable in this environment."""
    try:
        solver = pulp.getSolver(solver_name, msg=False)
        if solver is not None and solver.available():
            return True, solver
    except Exception:
        pass
    return False, None


class SciPyHiGHSPuLPSolver(LpSolver_API):
    """
    PuLP 4.3.1 LpSolver_API backend powered by SciPy's embedded C++ HiGHS MILP solver.

    Builds exact linear matrices directly from a PuLP `LpProblem` and solves mixed-integer
    / binary programs via `scipy.optimize.milp` (HiGHS branch-and-cut).
    """

    name = "SciPy_HiGHS"

    def __init__(
        self,
        mip: bool = True,
        msg: bool = False,
        timeLimit: float | None = None,
        gapRel: float | None = None,
        gapAbs: float | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(mip=mip, msg=msg, timeLimit=timeLimit, **kwargs)
        self.gapRel = gapRel
        self.gapAbs = gapAbs
        self._last_result: Any = None
        self._last_sense: int = pulp_const.LpMinimize
        self._last_obj_constant: float = 0.0
        self._solver_log: list[str] = []

    def available(self) -> bool:
        return hasattr(scipy_opt, "milp")

    def buildSolverModel(self, lp: pulp.LpProblem) -> None:
        variables = lp.variables()
        n_vars = len(variables)
        self._last_sense = int(lp.sense)
        self._last_obj_constant = float(lp.objective.constant or 0.0)

        # Objective vector (scipy.optimize.milp always minimizes c^T x)
        sign = -1.0 if lp.sense == pulp_const.LpMaximize else 1.0
        c = np.zeros(n_vars, dtype=float)
        for var, coeff in lp.objective.items():
            c[int(var.id)] += sign * float(coeff)

        lb = np.array(
            [-np.inf if v.lowBound is None else float(v.lowBound) for v in variables],
            dtype=float,
        )
        ub = np.array(
            [np.inf if v.upBound is None else float(v.upBound) for v in variables],
            dtype=float,
        )
        integrality = np.array(
            [
                1 if (self.mip and v.cat in (pulp_const.LpInteger, pulp_const.LpBinary)) else 0
                for v in variables
            ],
            dtype=int,
        )

        # Constraints matrix A and row bounds [con.getLb(), con.getUb()]
        constraints = lp.constraints()
        n_cons = len(constraints)
        A = np.zeros((n_cons, n_vars), dtype=float)
        row_lb = np.full(n_cons, -np.inf, dtype=float)
        row_ub = np.full(n_cons, np.inf, dtype=float)

        for r_idx, con in enumerate(constraints):
            for var, coeff in con.items():
                A[r_idx, int(var.id)] += float(coeff)
            c_lb = con.getLb()
            c_ub = con.getUb()
            if c_lb is not None:
                row_lb[r_idx] = float(c_lb)
            if c_ub is not None:
                row_ub[r_idx] = float(c_ub)

        options: dict[str, Any] = {"disp": bool(self.msg), "presolve": True}
        if self.timeLimit is not None and float(self.timeLimit) > 0.0:
            options["time_limit"] = float(self.timeLimit)
        if self.gapRel is not None and float(self.gapRel) >= 0.0:
            options["mip_rel_gap"] = float(self.gapRel)

        lp.solverModel = {
            "c": c,
            "integrality": integrality,
            "bounds": scipy_opt.Bounds(lb, ub),
            "constraints": (
                scipy_opt.LinearConstraint(A, row_lb, row_ub) if n_cons > 0 else None
            ),
            "options": options,
            "n_vars": n_vars,
            "n_cons": n_cons,
        }

    def configureSolver(self, lp: pulp.LpProblem) -> None:
        return None

    def callSolver(self, lp: pulp.LpProblem, *, changes: Any = None, **kwargs: Any) -> Any:
        m = lp.solverModel
        if m["n_vars"] == 0:
            return {
                "status": 0,
                "success": True,
                "message": "Model has zero variables; trivially optimal.",
                "x": np.zeros(0, dtype=float),
                "fun": 0.0,
                "mip_dual_bound": 0.0,
                "mip_gap": 0.0,
                "mip_node_count": 0,
            }
        res = scipy_opt.milp(
            c=m["c"],
            integrality=m["integrality"],
            bounds=m["bounds"],
            constraints=m["constraints"],
            options=m["options"],
        )
        self._last_result = res
        self._solver_log = [str(getattr(res, "message", ""))]
        return res

    def findSolutionValues(
        self, lp: pulp.LpProblem, result: Any = None
    ) -> tuple[pulp_const.LpSolveStatus, bool]:
        res = result if result is not None else self._last_result
        S = pulp_const.LpSolveStatus
        status_code = int(getattr(res, "status", 4) if not isinstance(res, dict) else res.get("status", 4))
        x_vec = getattr(res, "x", None) if not isinstance(res, dict) else res.get("x")
        has_primal = x_vec is not None and len(x_vec) == len(lp.variables())

        if has_primal:
            lp._model.set_variable_values([(idx, float(val)) for idx, val in enumerate(x_vec)])

        if status_code == 0:
            return S.Optimal, bool(has_primal)
        if status_code == 1:
            return S.TimeLimit, bool(has_primal)
        if status_code == 2:
            return S.Infeasible, False
        if status_code == 3:
            return S.Unbounded, False
        return S.Undefined, bool(has_primal)

    def findBestBound(self, lp: pulp.LpProblem) -> float | None:
        res = self._last_result
        if res is None:
            return None
        bound = getattr(res, "mip_dual_bound", None)
        if bound is None or not np.isfinite(float(bound)):
            return None
        sign = -1.0 if self._last_sense == pulp_const.LpMaximize else 1.0
        return float(sign * float(bound) + self._last_obj_constant)


def probe_available_solvers() -> list[SolverInfo]:
    """
    Inspect PuLP native solvers (CBC preferred if installed) and SciPy embedded HiGHS.
    """
    infos: list[SolverInfo] = []

    # 1. Check PuLP COIN_CMD (CBC)
    cbc_ok, cbc_obj = _detect_pulp_solver("COIN_CMD")
    infos.append(
        SolverInfo(
            key="COIN_CMD",
            display_name="COIN-OR CBC (PuLP COIN_CMD)",
            version="Installed" if cbc_ok else "Not installed in .venv",
            available=cbc_ok,
            is_preferred_cbc=True,
            detail=(
                f"Detected CBC executable: {getattr(cbc_obj, 'path', 'cbc')}"
                if cbc_ok
                else "PuLP 4.3.1 does not bundle CBC without optional `pulp[cbc]` / `cbc.exe` on PATH."
            ),
        )
    )

    # 2. Check HiGHS_CMD / HiGHS / GLPK_CMD / SCIP_CMD
    for key, label in (
        ("HiGHS", "HiGHS Python API (highspy)"),
        ("HiGHS_CMD", "HiGHS CLI Executable"),
        ("GLPK_CMD", "GLPK CLI Solver"),
        ("SCIP_CMD", "SCIP CLI Solver"),
    ):
        ok, _ = _detect_pulp_solver(key)
        if ok:
            infos.append(
                SolverInfo(
                    key=key,
                    display_name=label,
                    version="Installed",
                    available=True,
                    is_preferred_cbc=False,
                    detail=f"PuLP native solver '{key}' is available.",
                )
            )

    # 3. Verified SciPy embedded HiGHS MIP solver (via SciPyHiGHSPuLPSolver)
    scipy_avail = hasattr(scipy_opt, "milp")
    infos.append(
        SolverInfo(
            key="SciPy_HiGHS",
            display_name="HiGHS MILP via SciPy (scipy.optimize.milp)",
            version=f"SciPy {scipy.__version__}",
            available=scipy_avail,
            is_preferred_cbc=False,
            detail=(
                f"Embedded C++ HiGHS exact branch-and-cut MILP solver via SciPy {scipy.__version__} "
                "(bridged to PuLP LpProblem)."
                if scipy_avail
                else "scipy.optimize.milp is unavailable."
            ),
        )
    )
    return infos


def select_pulp_solver(
    solver_preference: str = "auto",
    time_limit_sec: float | None = 30.0,
    mip_rel_gap: float | None = 0.0,
    msg: bool = False,
) -> tuple[LpSolver, SolverInfo, list[str]]:
    """
    Return a verified PuLP MIP solver instance, its SolverInfo, and honest environment notes.

    Raises SolverUnavailableError if the requested or any verified MIP solver is missing.
    """
    notes: list[str] = []
    pref = solver_preference.strip()
    probes = {info.key: info for info in probe_available_solvers()}

    if pref == "none":
        raise SolverUnavailableError(
            "No MIP solver enabled (solver_preference='none'). "
            "Install `pulp[cbc]` (`cbcbox`), `highspy`, or enable SciPy HiGHS (`scipy.optimize.milp`)."
        )

    if pref == "COIN_CMD":
        if not probes["COIN_CMD"].available:
            raise SolverUnavailableError(
                "COIN-OR CBC (`COIN_CMD`) is not available in this Python environment. "
                "Install `pulp[cbc]` or add `cbc.exe` to PATH, or choose `auto` / `SciPy_HiGHS`."
            )
        kwargs: dict[str, Any] = {"msg": msg}
        if time_limit_sec is not None:
            kwargs["timeLimit"] = float(time_limit_sec)
        if mip_rel_gap is not None:
            kwargs["gapRel"] = float(mip_rel_gap)
        return pulp.getSolver("COIN_CMD", **kwargs), probes["COIN_CMD"], notes

    if pref == "auto":
        if probes["COIN_CMD"].available:
            kwargs = {"msg": msg}
            if time_limit_sec is not None:
                kwargs["timeLimit"] = float(time_limit_sec)
            if mip_rel_gap is not None:
                kwargs["gapRel"] = float(mip_rel_gap)
            return pulp.getSolver("COIN_CMD", **kwargs), probes["COIN_CMD"], notes

        notes.append(
            "COIN-OR CBC (pulp[cbc] / cbc.exe) is not present in this environment; "
            f"using verified exact HiGHS MILP backend ({probes['SciPy_HiGHS'].version}) for the PuLP model."
        )
        for alt in ("HiGHS", "HiGHS_CMD", "GLPK_CMD", "SCIP_CMD"):
            if alt in probes and probes[alt].available:
                return pulp.getSolver(alt, msg=msg), probes[alt], notes

        if probes["SciPy_HiGHS"].available:
            solver = SciPyHiGHSPuLPSolver(
                mip=True,
                msg=msg,
                timeLimit=time_limit_sec,
                gapRel=mip_rel_gap,
            )
            return solver, probes["SciPy_HiGHS"], notes

        raise SolverUnavailableError(
            "No compatible mixed-integer solver found. Install `pulp[cbc]` or `scipy>=1.9`."
        )

    if pref == "SciPy_HiGHS":
        if not probes["SciPy_HiGHS"].available:
            raise SolverUnavailableError("SciPy embedded HiGHS (`scipy.optimize.milp`) is unavailable.")
        if not probes["COIN_CMD"].available:
            notes.append(
                f"Solved PuLP MILP via SciPy embedded HiGHS ({probes['SciPy_HiGHS'].version}); COIN-OR CBC not installed."
            )
        solver = SciPyHiGHSPuLPSolver(
            mip=True,
            msg=msg,
            timeLimit=time_limit_sec,
            gapRel=mip_rel_gap,
        )
        return solver, probes["SciPy_HiGHS"], notes

    if pref in probes and probes[pref].available:
        return pulp.getSolver(pref, msg=msg), probes[pref], notes

    raise SolverUnavailableError(
        f"Requested solver '{solver_preference}' is unavailable in this environment."
    )


def classify_solve_status(stats: Any, solver: Any) -> dict[str, Any]:
    """
    Convert PuLP LpSolveStats and optional solver attributes into strict, honest status labels.

    Never labels a feasible incumbent or failed solve as 'Optimal'.
    """
    S = pulp_const.LpSolveStatus
    status = getattr(stats, "status", None)
    stat_has_sol = bool(getattr(stats, "has_solution", False))

    is_optimal = status == S.Optimal
    is_infeasible = status == S.Infeasible
    is_unbounded = status == S.Unbounded
    is_timelimit = status in (S.TimeLimit, S.GapLimit, S.IterationLimit, S.NodeLimit, S.SolutionLimit)

    has_feasible = bool(
        stat_has_sol
        or is_optimal
        or (
            isinstance(solver, SciPyHiGHSPuLPSolver)
            and solver._last_result is not None
            and getattr(solver._last_result, "x", None) is not None
        )
    )

    if is_optimal:
        label = "Optimal"
        feasible = True
    elif is_timelimit and has_feasible:
        label = "Feasible (Non-Optimal Incumbent)"
        feasible = True
    elif is_infeasible:
        label = "Infeasible"
        feasible = False
    elif is_unbounded:
        label = "Unbounded"
        feasible = False
    elif status == S.NotSolved or status == S.TimeLimit:
        label = "Not Solved"
        feasible = has_feasible
    else:
        label = "Solver Failure / Undefined"
        feasible = False

    best_bound = getattr(stats, "best_bound", None)
    gap = getattr(stats, "gap_rel", None)
    msg = ""
    node_count = getattr(stats, "nodes", None)
    if isinstance(solver, SciPyHiGHSPuLPSolver) and solver._last_result is not None:
        raw_res = solver._last_result
        raw_gap = getattr(raw_res, "mip_gap", None)
        if gap is None and raw_gap is not None and np.isfinite(float(raw_gap)):
            gap = float(raw_gap)
        msg = str(getattr(raw_res, "message", ""))
        raw_nodes = getattr(raw_res, "mip_node_count", None)
        if node_count is None and raw_nodes is not None:
            node_count = int(raw_nodes)

    return {
        "status_label": label,
        "is_optimal": bool(is_optimal),
        "is_feasible": bool(feasible),
        "is_infeasible": bool(is_infeasible),
        "best_bound": float(best_bound) if best_bound is not None and np.isfinite(float(best_bound)) else None,
        "mip_gap": float(gap) if gap is not None and np.isfinite(float(gap)) else None,
        "mip_node_count": node_count,
        "solver_message": msg,
        "solve_time_sec": float(getattr(stats, "time", 0.0) or 0.0),
    }
