"""Registry: source type -> (list function, detail function or None)."""
from . import boards, enterprise, more, pages, workday

ADAPTERS = {
    "workday": (workday.list_jobs, workday.load_detail),
    "greenhouse": (boards.greenhouse_list, None),
    "lever": (boards.lever_list, None),
    "ashby": (boards.ashby_list, None),
    "smartrecruiters": (enterprise.smartrecruiters_list, enterprise.smartrecruiters_detail),
    "oracle": (enterprise.oracle_list, enterprise.oracle_detail),
    "eightfold": (more.eightfold_list, more.eightfold_detail),
    "jibe": (enterprise.jibe_list, None),
    "amazon": (enterprise.amazon_list, None),
    "successfactors": (pages.successfactors_list, pages.successfactors_detail),
    "simplify": (pages.simplify_list, None),
    "jobright": (pages.jobright_list, None),
    "phenom": (more.phenom_list, more.phenom_detail),
    "avature": (more.avature_list, more.avature_detail),
    "icims": (more.icims_list, more.icims_detail),
    "adp": (more.adp_list, more.adp_detail),
    "apple": (more.apple_list, None),
}
