from fastapi import APIRouter, HTTPException, Query

from .. import jobs
from ..db import store
from ..models import OptimiseRequest, Scenario, Severity
from ..services import optimiser, safety

router = APIRouter(tags=["optimisation"])


@router.get("/recommendations")
def recommendations(scenario: Scenario | None = None, severity: Severity | None = None):
    """Member 2's best settings from the full study, all 18 cases or filtered (simulated)"""
    return {"recommendations": optimiser.recommendations(scenario, severity), "simulated": True}


@router.get("/recommendations/checked")
def checked(scenario: Scenario, severity: Severity):
    """Member 1's and Member 2's settings for one case after Member 3's safety rules; `settings` is the one to use (simulated)"""
    return safety.review(scenario, severity)


@router.get("/scenarios")
def scenarios():
    """stress levels of each scenario and severity, taken from the dataset"""
    scen, meta = optimiser.load_scenarios()
    return {"scenarios": scen.to_dict("records"), "dataset": meta, "simulated": True}


@router.post("/optimise", status_code=202)
def optimise(req: OptimiseRequest):
    """start a search for one scenario and severity; poll GET /jobs/{job_id} (simulated)"""
    params = req.model_dump()

    def work(p, progress):
        job_id = progress.job_id
        res = optimiser.run(p["scenario"], p["severity"], p["method"], p["budget"], p["seed"], progress, job_id)
        store.insert("optimiser_results", {"job_id": job_id, "scenario": res["scenario"], "severity": res["severity"],
                                           "method": res["method"], "budget": res["budget"], "seed": res["seed"],
                                           "best_settings": res["best_settings"], "predicted": res["predicted"],
                                           "simulated": True})
        res.pop("trials")                         # kept in data/trials/<job>.csv, served by /optimise/{id}/trials
        return res

    optimiser.scenario(req.scenario, req.severity)   # fail fast on a missing dataset
    job = jobs.submit("optimise", params, work, simulated=True)
    return {"job_id": job["id"], "status": job["status"], "poll": f"/jobs/{job['id']}", "simulated": True}


@router.get("/jobs")
def job_list(limit: int = Query(20, ge=1, le=200)):
    """newest first"""
    return {"jobs": [jobs.view(j) for j in store.list("jobs", limit=limit)]}


@router.get("/jobs/{job_id}")
def job(job_id: str):
    """status: queued, running, done or failed; `progress` while it runs, `result` when done, `error` when failed"""
    j = jobs.get(job_id)
    if j is None:
        raise HTTPException(404, "no such job")
    return j


@router.get("/optimise/{job_id}/trials")
def trials(job_id: str):
    """every trial of a search, for charts (simulated). While it runs (`finished` false) each trial has its outcome and score
    but not its settings; poll again until `finished` is true for the full rows."""
    found = optimiser.read_trials(job_id)
    if found is None:
        raise HTTPException(404, "no trials for that job (not started, or not an optimiser job)")
    rows, finished = found
    return {"job_id": job_id, "trials": rows, "finished": finished, "simulated": True}
