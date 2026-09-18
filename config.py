# Configuration settings for the F1 prediction project

# Cache directory for FastF1
CACHE_DIR = "./cache"

# Years to include in analysis. Extend the upper bound as each season
# finishes (or partway through - build_training_dataset skips any
# circuit/year pair whose race/qualifying hasn't happened yet, so including
# the current in-progress season is safe). Previously frozen at
# range(2018, 2024): the deployed models never saw any team that started
# racing after 2023 (Cadillac, Audi, Racing Bulls, ...), which is a much
# bigger source of prediction error than any feature-weighting choice - see
# the 2026-09 audit.
ANALYSIS_YEARS = range(2018, 2027)

# Random state for reproducibility
RANDOM_STATE = 42

# Model parameters
MODEL_PARAMS = {
    'n_estimators': 100,
    'learning_rate': 0.1,
    'max_depth': 5,
    'random_state': RANDOM_STATE
}