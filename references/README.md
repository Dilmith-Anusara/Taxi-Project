# References

Open-access papers on ML engineering and on travel time estimation, downloaded 2026-11-04 from the official or author-hosted sources linked below. The PDFs are not committed to git (see `.gitignore`); this list says where to get each one.

## Read in this order

| # | File | What it is | Why it matters here | Stage |
|---|---|---|---|---|
| 1 | `wang2016_simple_baseline_travel_time_nyc_taxi.pdf` | Wang, Li, Kuo, Kifer (2016). *A Simple Baseline for Travel Time Estimation using Large-Scale Trip Data.* [arXiv:1512.08580](https://arxiv.org/abs/1512.08580) | Same problem and same data source (NYC TLC trips). Estimates trip time from similar past trips, close to our table baseline. Trains on Jan–Nov and tests on December (a time-based split), tests 1 week to 11 months of training history, filters outliers, and reports how much of the test set the training data covers. | look, clean, baseline, model |
| 2 | `breck2019_data_validation_for_ml.pdf` | Breck, Polyzotis, Roy, Whang, Zinkevich (2019). *Data Validation for Machine Learning.* SysML 2019. [PDF](https://mlsys.org/Conferences/2019/doc/2019/167.pdf) | How Google checks each new batch of data before training: schemas, expected values, and comparing one batch with the next. The basis for the per-month checks on our monthly files. | look, pipeline, monitor |
| 3 | `sculley2015_hidden_technical_debt_ml_systems.pdf` | Sculley et al. (2015). *Hidden Technical Debt in Machine Learning Systems.* NeurIPS 2015. [PDF](https://proceedings.neurips.cc/paper/2015/file/86df7dcfd896fcaf2674f757a2463eba-Paper.pdf) | Why the model is a small part of an ML system and the data, pipeline and monitoring are most of the work. Short and widely cited. | all; read before pipeline |
| 4 | `breck2017_ml_test_score_production_readiness.pdf` | Breck, Cai, Nielsen, Salib, Sculley (2017). *The ML Test Score: A Rubric for ML Production Readiness and Technical Debt Reduction.* IEEE Big Data. [PDF](https://research.google.com/pubs/archive/aad9f93b86b7addfea4c419b9100c6cdd26cacea.pdf) | 28 concrete tests for data, model, infrastructure and monitoring. Usable as a checklist for this project. | pipeline, serve, monitor |
| 5 | `rabanser2019_failing_loudly_dataset_shift.pdf` | Rabanser, Günnemann, Lipton (2019). *Failing Loudly: An Empirical Study of Methods for Detecting Dataset Shift.* NeurIPS 2019. [arXiv:1810.11953](https://arxiv.org/abs/1810.11953) | Methods for detecting when new data no longer looks like the training data. More technical; read when the monitor stage starts. | monitor |

## Links only (not downloaded)

- **Zinkevich, *Rules of Machine Learning: Best Practices for ML Engineering*** (Google). Web page only, no official PDF: <https://developers.google.com/machine-learning/guides/rules-of-ml/>. 43 practical rules, e.g. "keep the first model simple and get the infrastructure right". Easy to read; good alongside #3.
- **Kaufman, Rosset, Perlich, Stitelman (2012), *Leakage in Data Mining: Formulation, Detection, and Avoidance.*** ACM TKDD. <https://doi.org/10.1145/2382577.2382579>. The standard paper on leakage. Not downloaded: no free official copy was found.
