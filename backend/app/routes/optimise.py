from fastapi import APIRouter, HTTPException

from .. import jobs
from ..db import store
from ..models import OptimiseRequest
from ..services import optimiser

router = APIRouter(tags=["optimisation"])


@router.get("/recommendations")
def recommendations(scenario: str | None = None, severity: str | None = None):
    """instant best settings from the full study (simulated)"""
    rows = optimiser.recommendations(scenario, severity)
    if not rows:
        raise HTTPException(404, "no recommendation for that scenario/severity")
    return {"recommendations": rows, "simulated": True}


@router.get("/scenarios")
def scenarios():
    scen, meta = optimiser.load_scenarios()
    return {"scenarios": scen.to_dict("records"), "dataset": meta, "simulated": True}


@router.post("/optimise", status_code=202)
def optimise(req: OptimiseRequest):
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

    optimiser.scenario(req.scenario, req.severity)   # fail fast on bad input / missing dataset
    job = jobs.submit("optimise", params, work, simulated=True)
    return {"job_id": job["id"], "status": job["status"], "simulated": True}


@router.get("/jobs/{job_id}")
def job(job_id: str):
    j = jobs.get(job_id)
    if j is None:
        raise HTTPException(404, "no such job")
    return j


@router.get("/optimise/{job_id}/trials")
def trials(job_id: str):
    rows = optimiser.read_trials(job_id)
    if rows is None:
        raise HTTPException(404, "no trials for that job (not finished, or not an optimiser job)")
    return {"job_id": job_id, "trials": rows, "simulated": True}
