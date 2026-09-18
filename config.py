# Configuration settings for the F1 prediction project

# Cache directory for FastF1
CACHE_DIR = "./cache"

# Years to include in analysis
ANALYSIS_YEARS = range(2018, 2024)

# Random state for reproducibility
RANDOM_STATE = 42

# Model parameters
MODEL_PARAMS = {
    'n_estimators': 100,
    'learning_rate': 0.1,
    'max_depth': 5,
    'random_state': RANDOM_STATE
}